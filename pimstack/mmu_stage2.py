"""Stage 2: independently verified finite-resource native MMU, not OoO timing."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import platform
from pathlib import Path
import subprocess
import sys
import traceback
from datetime import datetime, timezone

from .experiments import source_identity
from .isa import expand_pim_addresses, hardware_view
from .model import GemvProblem, HardwareContext, PagePolicy
from .plan import compile_plan
from .runtime import PIMRuntime, allocate_runtime_buffers
from .trace import read_trace, write_trace
from .validation import validate_trace

CHAMPSIM_BASE = "37b76347b30ae78d014c25e7f56d2e8077574e7e"


def native_config(profile: dict) -> dict[str, int]:
    """Translate supported fields explicitly; reject unimplemented semantics."""
    if profile["schema"] != "pim-gemv-mmu-profile-v2":
        raise ValueError("Stage 2 requires the v2 profile with explicit timing choices")
    table = profile["page_table"]
    expected = {"levels": 4, "base_page_bytes": 4096, "pte_bytes": 8,
                "pte_cache_line_bytes": 64, "ptes_per_cache_line": 8}
    if any(table[key] != value for key, value in expected.items()):
        raise ValueError("Only 4-level radix / 4KB tables / 8B PTE / 64B reads implemented")
    if profile["replacement"]["baseline"] != "LRU":
        raise ValueError("Only LRU replacement implemented")
    t = profile["stage2_timing"]
    if t["probe_order"] != ["L1 DTLB", "prefetch buffer", "STLB", "PSC", "PTE memory"]:
        raise ValueError("Only sequential L1 -> PB -> STLB -> PSC probing implemented")
    if t["miss_allocations_per_level_per_cycle"] != 1:
        raise ValueError("Only one miss allocation per level/cycle implemented")
    result = {}
    for native, key in (("l1", "l1_dtlb"), ("stlb", "stlb"), ("pb", "translation_prefetch_buffer")):
        for field in ("entries", "ways", "latency"):
            result[f"{native}_{field}"] = profile[key]["latency_cycles" if field == "latency" else field]
    for name in ("pml4", "pdp", "pd"):
        for field in ("entries", "ways"):
            result[f"{name}_{field}"] = profile["page_structure_cache"][name][field]
    result.update(
        l1_mshrs=profile["l1_dtlb"]["mshrs"], stlb_mshrs=profile["stlb"]["mshrs"],
        ptw_queue_entries=profile["page_table_walker"]["pending_queue_entries"],
        walkers=profile["page_table_walker"]["max_concurrent_misses"],
        walk_ports=profile["page_table_walker"]["walks_initiated_per_cycle"],
        ingress=t["ingress_requests"], max_waiters=t["max_waiters_per_mshr"],
        demand_quota=t["demand_priority_quota"], psc_latency=profile["page_structure_cache"]["latency_cycles"],
        memory_latency=t["memory"]["read_latency_cycles"], memory_slots=t["memory"]["max_outstanding_lines"],
        memory_ports=t["memory"]["requests_issued_per_cycle"],
        merge_memory_lines=int(t["memory"]["merge_inflight_same_line"]),
        fill_ports=t["walk_result_fills_per_cycle"], l1_ports=t["lookup_ports_per_cycle"]["l1_dtlb"],
        stlb_ports=t["lookup_ports_per_cycle"]["stlb"], pb_ports=t["lookup_ports_per_cycle"]["prefetch_buffer"],
    )
    if any(type(value) is not int or value < (0 if key == "merge_memory_lines" else 1)
           for key, value in result.items()):
        raise ValueError("Timing parameters must be positive integers (merge flag is 0/1)")
    return result


def export_replay(trace_path: Path, replay_path: Path, explain_path: Path) -> dict[int, dict]:
    """No annotated PIM footprint/page size is used to derive request addresses.

    Maps initialize the simulated OS radix tree, and separately feed the PA
    oracle. The MMU Request contains no page size, PA, mb/kb, or future records.
    Crossing an unknown page is conservatively split at the minimum 4KB size.
    """
    trace = read_trace(trace_path)
    validate_trace(trace)
    oracle, explanations = {}, []
    lines = []
    asid = int(trace.header["asid"])
    for vm_map in trace.vm_maps:
        for segment in vm_map["segments"]:
            size = int(segment["page_size"])
            for offset in range(0, int(segment["length"]), size):
                lines.append(f"M {asid} {segment['va_base'] + offset} {segment['pa_base'] + offset} {size.bit_length() - 1} 1 1")
    pt = trace.page_table
    for ins in trace.events:
        if ins["event"] == "PIM_OP":
            accesses = expand_pim_addresses(hardware_view(ins))
        elif ins["operation"] == "VPMOVZXWD":
            accesses = ([{"operand": "result", "va": ins["result_va"], "length": ins["valid_lanes"] * 2, "access": "R"}]
                        if ins["valid_lanes"] else [])
        elif ins["operation"] == "VMOVDQU16":
            accesses = [{"operand": "result", "va": ins["result_va"], "length": ins["valid_outputs"] * 2, "access": "W"}]
        else:
            accesses = []
        for access in accesses:
            cursor, end = int(access["va"]), int(access["va"]) + int(access["length"])
            while cursor < end:
                length = min(end - cursor, 4096 - cursor % 4096)
                tag = len(oracle)
                lines.append(f"R {tag} {asid} {cursor} 0 {int(access['access'] == 'W')}")
                pte = pt.translate(cursor)
                oracle[tag] = {"va": cursor, "pa": pte.pa_base + cursor - pte.va_base,
                               "page_shift": pte.page_size.bit_length() - 1, "fault": 0}
                explanations.append({"tag": tag, "event_seq": ins["event_seq"], "pc": ins["pc"],
                    "operation": ins["operation"], "operand": access["operand"], "va": cursor,
                    "bytes": length, "access": access["access"], "mb": ins.get("mb"), "kb": ins.get("kb")})
                cursor += length
    replay_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    explain_path.write_text("\n".join(json.dumps(x, sort_keys=True) for x in explanations) + "\n", encoding="utf-8")
    return oracle


def stage2(output: str | Path, artifact_dir: str | Path, champsim_root: str | Path,
           profile_path: str | Path | None = None) -> dict:
    root = Path(__file__).resolve().parents[1]
    output, artifacts, champ = Path(output).resolve(), Path(artifact_dir).resolve(), Path(champsim_root).resolve()
    output.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    native = root / "native/mmu"
    profile_path = Path(profile_path or root / "configs/xeon6_mmu_baseline.json").resolve()
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    result = {"stage": 2, "status": "running", "created_utc": datetime.now(timezone.utc).isoformat(),
              "environment": {"host": platform.node(), "platform": platform.platform(),
                              "python": sys.version, "executable": sys.executable},
              "source": source_identity(root), "profile": profile, "cases": [], "commands": [],
              "scope": "standalone finite-resource data MMU and real ChampSim clock adapter",
              "not_validated": ["O3_CPU integration", "one-ROB PIM and ZMM rename timing", "full CPU/LLM trace",
                                "native PIM execution", "DRAM timing", "prefetch algorithm performance", "GEMV execution cycles/IPC"]}

    def run(command, name: str, cwd=root, stdout_path=None, timeout=300):
        command = [str(x) for x in command]
        process = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
        stdout_log = process.stdout
        if len(stdout_log) > 20000:
            stdout_log = (f"[large stdout: {len(process.stdout)} chars, sha256="
                          f"{hashlib.sha256(process.stdout.encode()).hexdigest()}; "
                          f"full response file: {stdout_path or 'not retained (duplicate sanitizer/replay check)'}]\n"
                          + stdout_log[:4096] + "\n[remaining stdout omitted from report log]\n")
        log = "$ " + " ".join(command) + "\n" + stdout_log + "\nSTDERR:\n" + process.stderr
        (output / f"{name}.log").write_text(log, encoding="utf-8")
        result["commands"].append({"name": name, "command": command, "exit_code": process.returncode})
        if stdout_path:
            Path(stdout_path).write_text(process.stdout, encoding="utf-8")
        if process.returncode:
            raise RuntimeError(f"stage2 gate failed: {name}; see {output / (name + '.log')}")
        return process

    failure = None
    try:
        if platform.system() != "Linux":
            raise RuntimeError("Stage 2 acceptance must run on the Linux server with CMake/C++; export/unit tests are portable")
        native_values = native_config(profile)
        config_path = artifacts / "mmu.config"
        config_path.write_text("".join(f"{key} {value}\n" for key, value in sorted(native_values.items())), encoding="utf-8")
        result["native_config"] = native_values
        result["champsim"] = {"path": str(champ), "base_commit": CHAMPSIM_BASE,
            "head": run(["git", "rev-parse", "HEAD"], "champsim_head", cwd=champ).stdout.strip(),
            "origin": run(["git", "remote", "get-url", "origin"], "champsim_origin", cwd=champ).stdout.strip()}
        run(["git", "merge-base", "--is-ancestor", CHAMPSIM_BASE, "HEAD"], "champsim_base_ancestor", cwd=champ)
        # The existing GEMM/STAR pipeline is pinned and untouched by Stage 2.
        run(["git", "diff", "--exit-code", CHAMPSIM_BASE, "--", "inc", "src"], "champsim_core_unchanged", cwd=champ)
        copies = {}
        for path in sorted(native.iterdir()):
            if not path.is_file():
                continue
            counterpart = champ / "pim_mmu" / path.name
            expected = path.read_bytes().replace(b"\r\n", b"\n")
            if not counterpart.is_file() or counterpart.read_bytes().replace(b"\r\n", b"\n") != expected:
                raise ValueError(f"ChampSim module differs from canonical source: {counterpart}")
            copies[path.name] = hashlib.sha256(expected).hexdigest()
        result["champsim"]["module_hashes"] = copies
        result["environment"]["compiler"] = run(["c++", "--version"], "compiler").stdout.splitlines()[0]
        result["environment"]["cpu"] = run(["lscpu"], "cpu").stdout
        native_tests = None
        for mode in ("release", "sanitizers"):
            build = artifacts / f"build-{mode}"
            run(["cmake", "-S", native, "-B", build, f"-DCHAMPSIM_ROOT={champ}",
                 "-DCMAKE_BUILD_TYPE=Release" if mode == "release" else "-DCMAKE_BUILD_TYPE=Debug",
                 f"-DPIM_MMU_SANITIZE={'ON' if mode == 'sanitizers' else 'OFF'}"], f"configure_{mode}")
            run(["cmake", "--build", build, "-j", "4"], f"build_{mode}")
            run(["ctest", "--test-dir", build, "--output-on-failure"], f"ctest_{mode}")
            test_output = run([build / "mmu_tests", "--config", config_path], f"native_tests_{mode}").stdout
            cases = [line.split("\t")[1] for line in test_output.splitlines() if line.startswith("PASS\t")]
            if not cases or "FAIL\t" in test_output:
                raise AssertionError("native test list empty or failed")
            result[f"native_tests_{mode}"] = cases
            native_tests = len(cases)
        binary = artifacts / "build-release/mmu_replay"
        # Tiny tail, many 4KB pages, then a genuine mixed allocation >2MB.
        for m, k in ((37, 65), (4096, 64), (8193, 129)):
            for policy in PagePolicy:
                for pairs in (1, 4):
                    name = f"m{m}_k{k}_r{pairs}_{policy.value}"
                    problem, hw = GemvProblem(m, k, beta=1.0), HardwareContext(pacc_registers=pairs)
                    runtime = PIMRuntime(compile_plan(problem, hw), allocate_runtime_buffers(problem, hw, trace_only=True), page_policy=policy)
                    trace_path = write_trace(runtime, artifacts / f"{name}.jsonl")
                    validation = validate_trace(trace_path)
                    replay_path = artifacts / f"{name}.requests.txt"
                    oracle = export_replay(trace_path, replay_path, artifacts / f"{name}.requests.explain.jsonl")
                    process = run([binary, config_path, replay_path], f"replay_{name}", stdout_path=artifacts / f"{name}.responses.csv")
                    actual = list(csv.DictReader(io.StringIO(process.stdout)))
                    if len(actual) != len(oracle) or len({int(r["tag"]) for r in actual}) != len(oracle):
                        raise AssertionError("missing or duplicate MMU responses")
                    for row in actual:
                        expected = oracle[int(row["tag"])]
                        if any(int(row[key]) != value for key, value in expected.items()):
                            raise AssertionError(f"PA/page-size oracle mismatch: {name}: {row}")
                    digest = hashlib.sha256(json.dumps(sorted((int(r["tag"]), int(r["pa"]), int(r["page_shift"])) for r in actual)).encode()).hexdigest()
                    result["cases"].append({"name": name, "m": m, "k": k, "accumulator_pairs": pairs,
                        "policy": policy.value, "requests": len(oracle), "status": "passed", "pa_signature": digest,
                        "page_shifts_seen": sorted({int(r["page_shift"]) for r in actual}),
                        "address_signature": validation["address_stream_sha256"], "counter_log": process.stderr.strip()})
                    # Re-run a tail + a genuine mixed-page replay with sanitizers.
                    if (m, policy.value, pairs) in ((37, "4k", 1), (8193, "mixed", 4)):
                        sanitized = run([artifacts / "build-sanitizers/mmu_replay", config_path, replay_path], f"replay_sanitizers_{name}")
                        if sanitized.stdout != process.stdout or sanitized.stderr != process.stderr:
                            raise AssertionError("sanitizer/release replay outputs differ")
        # Determinism includes completion cycles and order, not just final PA.
        first = artifacts / "m37_k65_r1_4k"
        replay = run([binary, config_path, str(first) + ".requests.txt"], "deterministic_replay")
        if replay.stdout != Path(str(first) + ".responses.csv").read_text(encoding="utf-8"):
            raise AssertionError("non-deterministic native replay")
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], "python_regression")
        result["status"] = "passed"
        result["summary"] = {"native_tests_per_build": native_tests, "build_modes": 2,
            "champsim_adapter_ctest_per_build": 1, "trace_cases": len(result["cases"]),
            "translations_checked": sum(c["requests"] for c in result["cases"]), "deterministic_replay": True}
    except Exception as exc:
        failure = exc
        result["status"] = "failed"
        result["error"] = traceback.format_exc()
    (output / "results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    passed = result["status"] == "passed"
    lines = ["# 第2阶段：有限资源 MMU 验收报告", "", f"状态：**{'通过' if passed else '失败'}**。", "",
        f"运行机器：`{platform.node()}`；源码指纹：`{result['source']['source_sha256']}`。", "",
        "本报告验证翻译模块，不报告 GEMV execution cycles、IPC 或预取加速比。", "",
        "## 已验收的边界", "",
        "四级 radix 页表；4KB/2MB/1GB 叶子及共存；DTLB/PB/STLB 顺序探测；split PSC；",
        "有限 MSHR、PTW、页表读端口与并发；同4KB页合并；有限等待者；带配额的 demand/prefetch 仲裁；",
        "逐请求 PA、权限/缺页响应；ChampSim 原生 operable/clock 驱动的一致性。", "",
        "尚未接入 ChampSim O3_CPU/ROB/LSQ，也未经过其 stock cache/DRAM 路径。旧 GEMM/STAR 核心保持不变。", "",
        "## 可手算时延（无排队、空缓存）", "",
        "默认：L1 1 + PB 2 + STLB 8 + PSC 2 + 每级页表内存50周期。", "",
        "| 路径 | 默认周期 | 原因 |", "|---|---:|---|",
        "| DTLB hit | 1 | 不进入下一级 |", "| PB hit | 3 | 1+2，demand提升并移除PB项 |",
        "| STLB hit | 11 | 1+2+8 |", "| cold 4KB | 213 | 1+2+8+2+4×50 |",
        "| cold 2MB | 163 | PDE作为叶子，读3级 |", "| cold 1GB | 113 | PDP作为叶子，读2级 |",
        "| 最深PSC hit、只剩叶子 | 63 | 1+2+8+2+50 |", "",
        "这些是明确配置下的模型值，不是 Intel Xeon 6 实测时延。自定义配置的实际值见 native_tests 日志。", "",
        "## 服务器运行结果", "", "```json", json.dumps(result.get("summary", {}), ensure_ascii=False, indent=2), "```", "",
        "| M | K | ZMM pairs | 页策略 | 核对请求数 | 观察到的 page shift |", "|---:|---:|---:|---|---:|---|"]
    lines.extend(f"| {c['m']} | {c['k']} | {c['accumulator_pairs']} | {c['policy']} | {c['requests']} | {c['page_shifts_seen']} |" for c in result["cases"])
    lines.extend(["", "每条请求的来源见 artifacts 下 requests.explain.jsonl：tag → PC/event_seq → operand/mb/kb → VA。",
        "响应文件按 tag 对照；解释字段不进入 C++ MMU。请求由当前指令地址操作数展开，不读取注释 footprint。", "",
        "此 replay 每周期尝试喂入一条地址，最多32个未完成请求；忽略PIM边界/依赖，仅用于翻译功能与资源压力验收。",
        "其中的 cycles 是 feeder/MMU排空周期，绝不是 GEMV或CPU执行周期。", "",
        "## 证据与下一阶段", "", "完整配置、测试名称、源码hash、固定ChampSim基线与逐case结果见 results.json；编译/测试证据见同目录 *.log。",
        "下一阶段才把批量地址挂在一条PIM ROB指令下，处理ZMM RAW、全部翻译完成门控和固定PIM计算L/II。", ""])
    if failure:
        lines.extend(["失败原因：", "```text", result["error"], "```"])
    (output / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    if failure:
        raise failure
    return {"stage": 2, "status": "passed", "report": str(output / "REPORT.md"), **result["summary"]}
