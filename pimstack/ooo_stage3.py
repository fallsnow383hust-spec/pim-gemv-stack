"""Actual ChampSim O3_CPU integration gate; never call it full-LLM timing."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import traceback

from .experiments import source_identity
from .isa import expand_pim_addresses, hardware_view
from .mmu_stage2 import native_config
from .model import GemvProblem, HardwareContext, PagePolicy
from .plan import compile_plan
from .runtime import PIMRuntime, allocate_runtime_buffers
from .trace import read_trace, write_trace
from .validation import validate_trace

CHAMPSIM_STAGE2 = "c1295e2c87e58397f5ac341fe90f289b279021b0"


def variants(profile: dict) -> dict[str, dict]:
    result = {}
    for name in ("baseline", "late_address", "serial_engine", "ideal_translation"):
        item = deepcopy(profile)
        if name == "late_address":
            item["pim"]["early_translation"] = False
        elif name == "serial_engine":
            item["pim"]["inflight"] = 1
        elif name == "ideal_translation":
            item["pim"]["ideal_translation"] = True
        result[name] = item
    return result


def validate_audit(trace_path: str | Path, audit: dict, profile: dict) -> dict:
    """Independent PA and architectural-source-version check of native timing."""
    trace = read_trace(trace_path)
    validate_trace(trace)
    actual = audit["instructions"]
    summary = audit["summary"]
    def require(value: bool, message: str):
        if not value:
            raise ValueError(message)
    require(summary["status"] == "passed", "native run did not retire successfully")
    require(len(actual) == len(trace.events) == summary["retired"], "one instruction/one retirement contract")
    require(sum(summary["cycle_partition"].values()) == summary["cycles"], "non-exclusive CPU cycle partition")
    require(summary["peak_rob"] <= profile["core"]["rob"], "ROB overflow")
    for name, key in (("peak_translation_queue", "translation_queue"), ("peak_ready_queue", "ready_queue"), ("peak_pim_inflight", "inflight")):
        require(summary[name] <= profile["pim"][key], "backend resource overflow")
    require(summary["peak_stock_lq"] == 0, "isolation data accesses leaked into stock LQ/cache path")
    hierarchy_enabled = profile.get("memory_hierarchy", {}).get("enabled", False)
    writer, completed, per_pc, engine_last = {}, {}, {}, {}
    global_submission_orders, per_cycle_submissions, instruction_intervals = [], {}, []
    previous_retire = 0
    total_addresses = total_data_accesses = pim_count = 0
    digest = hashlib.sha256()
    pt = trace.page_table
    for ins, row in zip(trace.events, actual):
        seq = ins["event_seq"] + 1
        require((row["id"], row["pc"]) == (seq, ins["pc"]), "native instruction identity/order changed")
        require(not row["fault"], "unexpected architectural fault")
        for key in ("dispatched", "renamed", "data_ready", "issued", "completed", "retired"):
            require(isinstance(row[key], int), f"missing timing {key}")
        require(row["dispatched"] <= row["renamed"] <= row["issued"] < row["completed"] < row["retired"], "pipeline stage ordering")
        require(row["retired"] >= previous_retire, "out-of-order architectural commit")
        previous_retire = row["retired"]
        if ins["event"] == "PIM_OP":
            kind, address_sources = 3, 3
            accesses = expand_pim_addresses(hardware_view(ins))
            pim_count += 1
        elif ins["operation"] == "VPMOVZXWD" and ins["valid_lanes"]:
            kind, address_sources = 1, 1
            accesses = [{"va": ins["result_va"], "length": ins["valid_lanes"] * 2, "access": "R"}]
        elif ins["operation"] == "VMOVDQU16":
            kind, address_sources = 2, 1
            accesses = [{"va": ins["result_va"], "length": ins["valid_outputs"] * 2, "access": "W"}]
        else:
            kind, address_sources, accesses = 0, 0, []
        require(row["kind"] == kind, "opcode classification changed")
        expected_producers = [0] * address_sources + [writer[reg] for reg in ins["source_registers"]]
        require(row["source_producers"] == expected_producers, "wrong renamed source version / RAW producer")
        require(len(row["physical_sources"]) == len(expected_producers), "missing physical source")
        require(len(row["physical_destinations"]) == len(ins["destination_registers"]), "wrong destination count")
        for producer in expected_producers:
            if producer:
                require(row["issued"] >= completed[producer], "issue before producer completed")
        if kind == 3:
            require(len(row["physical_destinations"]) == 2, "split/single-destination PIM")
            require(not set(row["physical_destinations"]).intersection(row["physical_sources"]), "read-modify-write must allocate fresh destination versions")
            require(row["completed"] >= row["issued"] + profile["pim"]["latency"], "PIM computation too short")
            engine = row["engine"]
            require(engine < profile["pim"]["engines"], "unknown engine")
            # Native issue is OoO: sort per-engine issue stamps after this loop.
            engine_last.setdefault(engine, []).append(row["issued"])
        pieces = []
        for access in accesses:
            cursor, end = access["va"], access["va"] + access["length"]
            while cursor < end:
                length = min(end - cursor, 4096 - cursor % 4096)
                pieces.append((cursor, length, access["access"] == "W"))
                cursor += length
        require([(a["va"], a["bytes"], a["write"]) for a in row["addresses"]] == pieces, "incorrect internal address expansion")
        total_addresses += len(pieces)
        if pieces:
            for key in ("translation_issue_start", "translation_issue_done", "translation_issue_span_cycles"):
                require(isinstance(row.get(key), int), f"missing multi-address injection timing {key}")
            orders = [a.get("submission_order") for a in row["addresses"]]
            require(all(isinstance(order, int) for order in orders), "missing global DTLB submission order")
            require(orders == list(range(orders[0], orders[0] + len(orders))),
                    "one instruction's translations were interleaved or reordered")
            require(row["translation_issue_start"] == row["addresses"][0]["submitted"],
                    "translation issue start is not the first submitted address")
            require(row["translation_issue_done"] == row["addresses"][-1]["submitted"],
                    "translation issue end is not the last submitted address")
            require(row["translation_issue_span_cycles"] ==
                    row["translation_issue_done"] - row["translation_issue_start"] + 1,
                    "translation issue span is inconsistent")
            instruction_intervals.append((orders[0], orders[-1], row["id"]))
            global_submission_orders.extend(orders)
        for address in row["addresses"]:
            pte = pt.translate(address["va"])
            require(address["returned"] and not address["fault"], "missing/faulting translation")
            require(address["pa"] == pte.pa_base + address["va"] - pte.va_base and address["page_shift"] == pte.page_size.bit_length() - 1, "independent PA/page-size oracle mismatch")
            require(row["address_ready"] <= address["submitted"] <= address["completed"] < row["issued"], "address/translation execution gate")
            if not profile["pim"]["early_translation"]:
                require(address["submitted"] >= row["data_ready"], "late-address ablation leaked early work")
            if not profile["pim"]["ideal_translation"]:
                require("oracle" not in address["path"], "ideal oracle leaked into baseline")
            per_cycle_submissions[address["submitted"]] = per_cycle_submissions.get(address["submitted"], 0) + 1
        if hierarchy_enabled and kind in (1, 2):
            expected_data = []
            for address in row["addresses"]:
                cursor, end = address["pa"], address["pa"] + address["bytes"]
                while cursor < end:
                    length = min(end - cursor, 64 - cursor % 64)
                    expected_data.append((cursor, length, kind == 2))
                    cursor += length
            data = row.get("data_accesses", [])
            require([(a["pa"], a["bytes"], a["write"]) for a in data] == expected_data,
                    "incorrect post-translation CPU cache-line expansion")
            for access in data:
                require(row["translations_done"] <= access["submitted"] <= access["completed"] < row["issued"],
                        "CPU data hierarchy did not gate instruction execution")
            total_data_accesses += len(data)
        elif hierarchy_enabled:
            require(not row.get("data_accesses", []), "PIM/ALU bytes incorrectly entered CPU data cache")
        if pieces:
            require(row["translations_done"] == max(a["completed"] for a in row["addresses"]), "all-translations completion gate")
        digest.update(json.dumps([seq, expected_producers, [(a["va"], a["pa"], a["bytes"]) for a in row["addresses"]]], sort_keys=True).encode())
        pc = str(row["pc"])
        stat = per_pc.setdefault(pc, {"instructions": 0, "translation_requests": 0, "read_bytes": 0, "write_bytes": 0})
        stat["instructions"] += 1
        stat["translation_requests"] += len(pieces)
        stat["read_bytes"] += sum(n for _, n, write in pieces if not write)
        stat["write_bytes"] += sum(n for _, n, write in pieces if write)
        for reg in ins["destination_registers"]:
            writer[reg] = seq
        completed[seq] = row["completed"]
    for stamps in engine_last.values():
        stamps.sort()
        require(all(b - a >= profile["pim"]["initiation_interval"] for a, b in zip(stamps, stamps[1:])), "engine II violated")
    dtlb_width = summary.get("shared_dtlb_request_width")
    require(isinstance(dtlb_width, int) and dtlb_width > 0, "missing shared DTLB request width")
    require(dtlb_width == summary["mmu_config"]["l1_ports"], "PIM submission width differs from DTLB lookup width")
    require(all(count <= dtlb_width for count in per_cycle_submissions.values()), "shared DTLB request width exceeded")
    require(sorted(global_submission_orders) == list(range(total_addresses)), "global DTLB submission order has gaps/duplicates")
    instruction_intervals.sort()
    require(all(left[1] < right[0] for left, right in zip(instruction_intervals, instruction_intervals[1:])),
            "cross-instruction VA round-robin detected")
    require(summary["translation_requests"] == summary["translation_responses"] == total_addresses, "translation conservation")
    require(summary["dtlb_request_slots"] == total_addresses, "DTLB request-slot accounting mismatch")
    require(summary["translation_groups_started"] == len(instruction_intervals), "multi-address group accounting mismatch")
    if hierarchy_enabled:
        require(summary["data_requests"] == summary["data_responses"] == total_data_accesses, "CPU data-cache response conservation")
    require(summary["pim_issued"] == pim_count, "wrong PIM issue count")
    return {"status": "passed", "instructions": len(actual), "pim_instructions": pim_count,
            "translations": total_addresses, "data_accesses": total_data_accesses,
            "semantic_signature": digest.hexdigest(), "per_pc": per_pc}


def stage3(output: str | Path, artifact_dir: str | Path, champsim_root: str | Path,
           champsim_deps: str | Path, profile_path: str | Path | None = None) -> dict:
    root = Path(__file__).resolve().parents[1]
    out, artifacts, champ, deps = map(lambda p: Path(p).resolve(), (output, artifact_dir, champsim_root, champsim_deps))
    out.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    result = {"stage": 3, "status": "running", "created_utc": datetime.now(timezone.utc).isoformat(),
        "source": source_identity(root), "environment": {"host": platform.node(), "platform": platform.platform(), "python": sys.version},
        "scope": "actual ChampSim O3_CPU compute-slice translation isolation", "commands": [], "cases": [],
        "not_validated": ["complete CPU/LLM workload trace", "real PIM numeric hardware execution", "stock data cache/DRAM timing",
                          "OS page fault recovery", "wrong-path PIM execution", "prefetch algorithm benefit"]}

    def run(command, name, cwd=root, timeout=300):
        p = subprocess.run([str(x) for x in command], cwd=cwd, capture_output=True, text=True, timeout=timeout)
        (out / f"{name}.log").write_text("$ " + " ".join(map(str, command)) + "\n" + p.stdout + "\nSTDERR:\n" + p.stderr, encoding="utf-8")
        result["commands"].append({"name": name, "command": list(map(str, command)), "exit_code": p.returncode})
        if p.returncode:
            raise RuntimeError(f"stage3 gate failed: {name}; see {out / (name + '.log')}")
        return p

    error = None
    try:
        if platform.system() != "Linux":
            raise RuntimeError("Stage 3 native acceptance runs on Linux with the pinned ChampSim worktree")
        profile = json.loads(Path(profile_path or root / "configs/stage3_translation_isolation.json").read_text(encoding="utf-8"))
        result["profile"] = profile
        result["champsim"] = {"base_commit": CHAMPSIM_STAGE2, "path": str(champ),
            "head": run(["git", "rev-parse", "HEAD"], "champsim_head", cwd=champ).stdout.strip()}
        run(["git", "merge-base", "--is-ancestor", CHAMPSIM_STAGE2, "HEAD"], "champsim_base", cwd=champ)
        patch = run(["git", "diff", CHAMPSIM_STAGE2, "--", "inc", "src"], "core_patch", cwd=champ).stdout
        expected = (root / "native/champsim_stage3/core.patch").read_text(encoding="utf-8")
        if patch.strip() != expected.strip():
            raise ValueError("actual ChampSim core differs from the reviewed canonical Stage 3 patch")
        hashes = {}
        for canonical, target in ((root / "native/mmu", champ / "pim_mmu"), (root / "native/champsim_stage3", champ / "pim_stage3")):
            for source in canonical.iterdir():
                if not source.is_file():
                    continue
                data = source.read_bytes().replace(b"\r\n", b"\n")
                copied = target / source.name
                if not copied.is_file() or copied.read_bytes().replace(b"\r\n", b"\n") != data:
                    raise ValueError(f"module copy mismatch: {copied}")
                hashes[str(copied.relative_to(champ))] = hashlib.sha256(data).hexdigest()
        for name in ("inc/instruction.h", "inc/ooo_cpu.h", "inc/register_allocator.h", "src/ooo_cpu.cc", "src/register_allocator.cc"):
            hashes[name] = hashlib.sha256((champ / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        result["champsim"]["file_hashes"] = hashes
        result["environment"]["compiler"] = run(["c++", "--version"], "compiler").stdout.splitlines()[0]
        run(["lscpu"], "cpu")
        for mode in ("release", "sanitizers"):
            build = artifacts / f"build-{mode}"
            run(["cmake", "-S", root / "native/champsim_stage3", "-B", build,
                f"-DCHAMPSIM_ROOT={champ}", f"-DCHAMPSIM_DEPS={deps}",
                "-DCMAKE_BUILD_TYPE=Release" if mode == "release" else "-DCMAKE_BUILD_TYPE=Debug",
                f"-DPIM_STAGE3_SANITIZE={'ON' if mode == 'sanitizers' else 'OFF'}"], f"configure_{mode}")
            run(["cmake", "--build", build, "-j", "4"], f"build_{mode}")
            tests = run([build / "pim_ooo", "--self-test"], f"native_tests_{mode}").stdout
            result[f"native_tests_{mode}"] = [line.split("\t")[1] for line in tests.splitlines() if line.startswith("PASS\t")]
            if not result[f"native_tests_{mode}"] or "FAIL\t" in tests:
                raise AssertionError("native self-test list empty/failed")
            run(["ctest", "--test-dir", build, "--output-on-failure"], f"ctest_{mode}")
        mmu_profile = json.loads((root / "configs/xeon6_mmu_baseline.json").read_text())
        result["mmu_profile"] = mmu_profile
        config_values = native_config(mmu_profile)
        mmu_config = artifacts / "mmu.config"
        mmu_config.write_text("".join(f"{k} {v}\n" for k, v in sorted(config_values.items())), encoding="utf-8")
        configs = variants(profile)
        for name, cfg in configs.items():
            (artifacts / f"{name}.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        binary = artifacts / "build-release/pim_ooo"
        for m, k in ((37, 65), (4096, 64), (8193, 129)):
            for policy in PagePolicy:
                for pairs in (1, 4):
                    name = f"m{m}_k{k}_r{pairs}_{policy.value}"
                    problem, hw = GemvProblem(m, k, beta=1.0), HardwareContext(pacc_registers=pairs)
                    runtime = PIMRuntime(compile_plan(problem, hw), allocate_runtime_buffers(problem, hw, trace_only=True), page_policy=policy)
                    trace_path = write_trace(runtime, artifacts / f"{name}.jsonl")
                    validate_trace(trace_path)
                    signatures = set()
                    for mode, cfg in configs.items():
                        audit_path = artifacts / f"{name}.{mode}.audit.json"
                        run([binary, artifacts / f"{mode}.json", mmu_config, trace_path, audit_path], f"run_{name}_{mode}")
                        audit = json.loads(audit_path.read_text())
                        checked = validate_audit(trace_path, audit, cfg)
                        signatures.add(checked["semantic_signature"])
                        result["cases"].append({"name": name, "m": m, "k": k, "pairs": pairs, "page_policy": policy.value, "mode": mode,
                            "validation": checked, "summary": audit["summary"]})
                        if mode == "baseline" and (m, pairs, policy.value) in ((37, 1, "4k"), (8193, 4, "mixed")):
                            other_path = artifacts / f"{name}.sanitizers.audit.json"
                            run([artifacts / "build-sanitizers/pim_ooo", artifacts / f"{mode}.json", mmu_config, trace_path, other_path], f"sanitizer_replay_{name}")
                            if json.loads(other_path.read_text()) != audit:
                                raise AssertionError("Release/sanitizer timing differs")
                    if len(signatures) != 1:
                        raise AssertionError("ablation changed architectural instructions/addresses/RAW semantics")
        # Prove annotations/future explanatory fields are not consumed by native
        # hardware. Corrupt ONLY explanatory metadata, retaining actual operands.
        original = artifacts / "m37_k65_r1_4k.jsonl"
        stripped = artifacts / "annotation_corruption.jsonl"
        rows = [json.loads(line) for line in original.read_text().splitlines()]
        for row in rows:
            if row["event"] in ("PIM_OP", "CPU_OP"):
                for key in ("footprints", "mb", "kb", "group", "dynamic_instance", "register_dependencies", "asm"):
                    if key in row:
                        row[key] = "deliberately corrupted explanation, not hardware input"
        stripped.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
        corruption_audit = artifacts / "annotation_corruption.audit.json"
        run([binary, artifacts / "baseline.json", mmu_config, stripped, corruption_audit], "no_annotation_oracle")
        reference = json.loads((artifacts / "m37_k65_r1_4k.baseline.audit.json").read_text())
        if json.loads(corruption_audit.read_text()) != reference:
            raise AssertionError("native timing depends on explanatory/oracle annotations")
        # Prior-stage core-independent MMU and all portable stack regressions.
        old_build = artifacts / "stage2-regression"
        run(["cmake", "-S", root / "native/mmu", "-B", old_build, f"-DCHAMPSIM_ROOT={champ}"], "stage2_configure")
        run(["cmake", "--build", old_build, "-j", "4"], "stage2_build")
        run(["ctest", "--test-dir", old_build, "--output-on-failure"], "stage2_regression")
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], "python_regression")
        result["status"] = "passed"
        result["summary"] = {"native_tests_per_build": len(result["native_tests_release"]), "build_modes": 2,
            "traces": 24, "timed_runs": len(result["cases"]),
            "instructions_checked": sum(c["validation"]["instructions"] for c in result["cases"]),
            "translations_checked": sum(c["validation"]["translations"] for c in result["cases"]),
            "annotation_corruption_invariant": True}
    except Exception as exc:
        error = exc
        result["status"] = "failed"
        result["error"] = traceback.format_exc()
    (out / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = ["# 第三阶段：真实 ChampSim OoO PIM 接入验收", "", f"状态：**{result['status']}**；机器：`{platform.node()}`。", "",
        "本阶段运行实际 O3_CPU::operate、RegisterAllocator、ROB执行/完成/提交路径。",
        "指令仍来自v8 compute slice，不是完整CPU/LLM trace；数值正确性由第一阶段验证，此处验证时序和依赖。", "",
        "## 验收规模", "", "```json", json.dumps(result.get("summary", {}), indent=2, ensure_ascii=False), "```", "",
        "## 四种模型仅改变一个因素", "",
        "baseline：有限MMU、允许地址先于ZMM数据准备；late_address：必须等全部源寄存器；",
        "serial_engine：PIM在途容量从64改为1；ideal_translation：仅去掉翻译等待，保留地址发送带宽、队列和计算参数。",
        "ideal_translation是明确标记的反事实oracle，不是预取器；不声称在任意配置下构成严格数学上界。", "",
        "## 按shape/page/blocking的compute-slice周期", "",
        "下表包含模型取指启动和最终提交；不包含被省略的GPR地址计算、循环分支、完整LLM其他kernel。",
        "所以不能称为真实LLM端到端时延。", "",
        "| case | baseline | late address | serial engine | ideal translation |", "|---|---:|---:|---:|---:|"]
    grouped = {}
    for case in result["cases"]:
        grouped.setdefault(case["name"], {})[case["mode"]] = case["summary"]["cycles"]
    for name, cycles in grouped.items():
        lines.append(f"| {name} | " + " | ".join(str(cycles.get(k, "未完成")) for k in ("baseline", "late_address", "serial_engine", "ideal_translation")) + " |")
    lines += ["", "## 保留的解释链", "",
        "每个audit中的id对应原event_seq+1；记录PC、物理源/目的寄存器、真实RAW producer、派生VA/PA、",
        "address_ready/data_ready/每个翻译完成/issue/complete/retire时间。双方ZMM在一次完成动作中同时有效，并在一条指令提交时更新。", "",
        "CPU周期归因每周期只进入一个bucket；每指令translation-only/RAW-only/joint等待单独列出，不把重叠等待相加当CPU停顿。", "",
        "## 假设和未完成部分", "",
        "PIM L=32、II=1、engine=1、在途上限64；这些是可配置黑盒，不是AiM实测。128B返回视为理想。",
        "使用统一的有限翻译队列；CPU load/store也经过第二阶段MMU，但数据缓存/DRAM和ITLB尚不模拟。",
        "内存排序保守；遇到精确fault停止，不提供OS异常恢复。GPR地址目前由v8记录提供，生产用完整marker trace留至后续阶段。",
        "没有启用预取算法；下一阶段才在已验收的同一时序模型里做无预取/传统策略比较。", "",
        "代码、配置、每个case及每PC贡献见results.json；大体积逐指令audit在服务器artifacts/stage3-server。", ""]
    if error:
        lines += ["```text", result["error"], "```"]
    (out / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    if error:
        raise error
    return {"stage": 3, "status": "passed", "report": str(out / "REPORT.md"), **result["summary"]}
