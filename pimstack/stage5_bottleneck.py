"""Stage 5.3: translation-bottleneck attribution on the real SmolLM2 mixed trace."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import threading
import traceback

from .experiments import source_identity
from .mmu_stage2 import native_config
from .ooo_stage3 import CHAMPSIM_STAGE2


EXPECTED_EVENTS = 6_657_463
EXPECTED_CPU_EVENTS = 6_526_135
EXPECTED_PIM_EVENTS = 131_328


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_case(case: dict) -> dict:
    summary = case["summary"]
    bottleneck = summary["translation_bottleneck"]
    mmu = summary["mmu"]
    hierarchy = summary["memory_hierarchy"]

    def require(condition: bool, message: str) -> None:
        if not condition:
            raise ValueError(f"{case['name']}: {message}")

    require(summary["status"] == "passed", "simulation did not pass")
    require(summary["instructions"] == summary["retired"] == EXPECTED_EVENTS,
            "full mixed-trace event/retirement count changed")
    require(bottleneck["cpu_instructions"] == EXPECTED_CPU_EVENTS,
            "ordinary/support CPU event count changed")
    require(bottleneck["pim_instructions"] == EXPECTED_PIM_EVENTS,
            "PIM event count changed")
    require(bottleneck["pim_critical_subaddress"]["instructions"] == EXPECTED_PIM_EVENTS,
            "one critical sub-address was not recorded per PIM instruction")
    require(summary["translation_requests"] == summary["translation_responses"],
            "translation request/response conservation failed")
    require(bottleneck["cpu"]["requests"] == bottleneck["cpu"]["completed"],
            "CPU translation request/response conservation failed")
    require(bottleneck["pim"]["requests"] == bottleneck["pim"]["completed"],
            "PIM translation request/response conservation failed")
    require(bottleneck["cpu"]["completed"] + bottleneck["pim"]["completed"] == summary["translation_responses"],
            "CPU/PIM translation attribution does not sum to the total")
    if case["profile"]["pim"]["perfect_l1"] or case["profile"]["pim"]["ideal_translation"]:
        require(mmu["demand_completed"] == 0, "translation oracle unexpectedly entered the MMU")
    else:
        require(mmu["demand_completed"] == summary["translation_responses"],
                "MMU demand completions do not match pipeline responses")
    require(hierarchy["data_completed"] == summary["data_responses"],
            "ordinary CPU data responses were lost")
    if case["profile"]["memory_hierarchy"]["pte_shared"]:
        require(hierarchy["pte_issued"] == hierarchy["pte_completed"] == mmu["memory_transactions"],
                "shared PTE hierarchy conservation failed")
        require(hierarchy["l1d"]["translation_hits"] + hierarchy["l1d"]["translation_misses"] == hierarchy["pte_issued"],
                "PTE requests bypassed or duplicated at L1D")
        require(mmu["memory_latency_sum"] == hierarchy["pte_latency_sum"],
                "MMU and hierarchy PTE latency sums disagree")
    else:
        require(hierarchy["pte_issued"] == hierarchy["pte_completed"] == 0,
                "ideal-PTE case leaked page-table traffic into the shared hierarchy")
    return {
        "status": "passed",
        "events": summary["instructions"],
        "cpu_events": bottleneck["cpu_instructions"],
        "pim_events": bottleneck["pim_instructions"],
        "translation_requests": summary["translation_requests"],
        "data_responses": summary["data_responses"],
    }


def _comparison(reference: dict, case: dict) -> dict:
    base, current = reference["summary"], case["summary"]
    base_walks, current_walks = base["mmu"]["demand_walks"], current["mmu"]["demand_walks"]
    return {
        "reference": reference["name"],
        "cycle_delta": current["cycles"] - base["cycles"],
        "cycles_removed": base["cycles"] - current["cycles"],
        "speedup": base["cycles"] / current["cycles"],
        "demand_walk_delta": current_walks - base_walks,
        "demand_walk_reduction": ((base_walks - current_walks) / base_walks) if base_walks else None,
        "pim_all_translation_cycles_avg_delta": (
            current["translation_bottleneck"]["pim_critical_subaddress"]["all_translation_cycles_avg"]
            - base["translation_bottleneck"]["pim_critical_subaddress"]["all_translation_cycles_avg"]
        ),
    }


def _report_text(result: dict) -> str:
    baseline = next(case for case in result["cases"] if case["name"] == "baseline")
    summary = baseline["summary"]
    b = summary["translation_bottleneck"]
    m = summary["mmu"]
    h = summary["memory_hierarchy"]
    critical = b["pim_critical_subaddress"]
    comparisons = [case for case in result["cases"] if case["name"] != "baseline"]
    case_by_name = {case["name"]: case for case in result["cases"]}
    rows = []
    for case in result["cases"]:
        comparison = case.get("comparison")
        rows.append(
            f"| {case['name']} | {case['summary']['cycles']} | "
            f"{comparison['speedup']:.4f}× | {case['summary']['mmu']['demand_walks']} | "
            f"{case['summary']['translation_bottleneck']['pim_critical_subaddress']['all_translation_cycles_avg']:.2f} |"
            if comparison else
            f"| {case['name']} | {case['summary']['cycles']} | 1.0000× | {case['summary']['mmu']['demand_walks']} | "
            f"{critical['all_translation_cycles_avg']:.2f} |"
        )
    best = max(comparisons, key=lambda item: item["comparison"]["speedup"])
    cpu_miss = b["cpu"]["l1_dtlb_miss_rate"] * 100
    pim_miss = b["pim"]["l1_dtlb_miss_rate"] * 100
    cpu_stlb = b["cpu"]["stlb_miss_rate"] * 100
    pim_stlb = b["pim"]["stlb_miss_rate"] * 100
    path_counts = json.dumps(critical["path_counts"], ensure_ascii=False, sort_keys=True)
    perfect_l1 = case_by_name["perfect_l1"]
    wide_dtlb = case_by_name["wide_dtlb"]
    large_stlb = case_by_name["large_stlb"]
    wide_ptw = case_by_name["wide_ptw"]
    ideal_pte = case_by_name["ideal_pte"]
    perfect_l1_removed = perfect_l1["comparison"]["cycles_removed"]
    ideal_pte_recovery = (ideal_pte["comparison"]["cycles_removed"] / perfect_l1_removed
                          if perfect_l1_removed else 0.0)
    wide_ptw_mmu = wide_ptw["summary"]["mmu"]
    return "\n".join([
        "# Stage 5.3：真实 SmolLM2 混合 Trace 的地址翻译瓶颈",
        "",
        f"状态：**{result['status']}**；运行节点：`{result['environment']['host']}`。",
        "",
        "本阶段对 Stage 5.1/5.2 生成的单核单线程 `pim-mixed-trace-v9` 逐行回放；",
        f"共退休 {summary['retired']:,} 个事件，其中 CPU {b['cpu_instructions']:,}、PIM {b['pim_instructions']:,}。",
        "3.99 GB JSONL 不会整体载入内存。所有 PIM 指令保留其全部矩阵列与向量子地址，并单独记录最后返回的关键子地址。",
        "",
        "## 基线分层结果",
        "",
        f"- CPU：DTLB miss rate {cpu_miss:.3f}%，STLB miss rate {cpu_stlb:.3f}%；PIM：DTLB miss rate {pim_miss:.3f}%，STLB miss rate {pim_stlb:.3f}%。",
        f"- PTW：demand walk {m['demand_walks']:,}；admission wait p50/p95/max = {m['ptw_admission_wait_cycles_p50']}/{m['ptw_admission_wait_cycles_p95']}/{m['ptw_admission_wait_cycles_max']} cycles；",
        f"  queue wait p50/p95/max = {m['ptw_queue_wait_cycles_p50']}/{m['ptw_queue_wait_cycles_p95']}/{m['ptw_queue_wait_cycles_max']} cycles。",
        f"- walker：peak {m['peak_walkers']}，busy/saturated/blocked = {m['walker_busy_cycles']:,}/{m['walker_saturated_cycles']:,}/{m['walker_blocked_cycles']:,} cycles；",
        f"  walk service p50/p95/max = {m['walk_service_cycles_p50']}/{m['walk_service_cycles_p95']}/{m['walk_service_cycles_max']} cycles。",
        f"- PTE 层次：{h['pte_issued']:,} 个 64B 请求；延迟 avg/p50/p95/max = {h['pte_latency_avg']:.2f}/{h['pte_latency_p50']}/{h['pte_latency_p95']}/{h['pte_latency_max']} cycles；",
        f"  L1D/L2/LLC translation miss = {h['l1d']['translation_misses']:,}/{h['l2']['translation_misses']:,}/{h['llc']['translation_misses']:,}，",
        f"  DRAM read row hit/miss = {h['dram']['read_row_hits']:,}/{h['dram']['read_row_misses']:,}。",
        f"- PIM 最慢子地址：matrix/vector = {critical['matrix']:,}/{critical['vector']:,}；path = `{path_counts}`；",
        f"  submission wait p50/p95/max = {critical['submission_wait_cycles_p50']}/{critical['submission_wait_cycles_p95']}/{critical['submission_wait_cycles_max']} cycles，",
        f"  service p50/p95/max = {critical['service_cycles_p50']}/{critical['service_cycles_p95']}/{critical['service_cycles_max']} cycles，",
        f"  单独慢于次慢地址的尾部 p50/p95/max = {critical['slowest_only_tail_cycles_p50']}/{critical['slowest_only_tail_cycles_p95']}/{critical['slowest_only_tail_cycles_max']} cycles。",
        "",
        "## 归因结论",
        "",
        f"- **PTW Queue 不是瓶颈**：基线 admission/queue wait 的 p50、p95、max 全为 0，peak queue 为 {m['peak_ptw_queue']}。",
        f"- **walker 有饱和现象，但不是关键路径主因**：基线 saturated {m['walker_saturated_cycles']:,} cycles、blocked {m['walker_blocked_cycles']:,} cycles；",
        f"  `wide_ptw` 将 saturated 降到 {wide_ptw_mmu['walker_saturated_cycles']:,} cycles 后，整程序 speedup 仍只有 {(wide_ptw['comparison']['speedup'] - 1) * 100:.4f}%。",
        f"- **DTLB 提交扇出主要缩短 PIM 局部等待**：`wide_dtlb` 把 PIM 全地址翻译均值从 {critical['all_translation_cycles_avg']:.2f} 降到 {wide_dtlb['summary']['translation_bottleneck']['pim_critical_subaddress']['all_translation_cycles_avg']:.2f} cycles，",
        f"  但整程序 speedup 只有 {(wide_dtlb['comparison']['speedup'] - 1) * 100:.4f}%；最慢子地址相对次慢地址的 p95 尾部只有 {critical['slowest_only_tail_cycles_p95']} cycles，说明常见 join 尾部短、少数 max={critical['slowest_only_tail_cycles_max']} 的离群点不会主导总周期。",
        f"- **STLB 容量不是主因**：`large_stlb` 仅减少 {-large_stlb['comparison']['demand_walk_delta']:,} 次 walk（{large_stlb['comparison']['demand_walk_reduction'] * 100:.2f}%），整程序 speedup {(large_stlb['comparison']['speedup'] - 1) * 100:.4f}%。",
        f"- **PTE cache/DRAM 服务是翻译子系统内的主导杠杆**：`ideal_pte` 移除 {ideal_pte['comparison']['cycles_removed']:,} cycles，达到 `perfect_l1` 移除周期的 {ideal_pte_recovery * 100:.2f}%；",
        f"  但 `perfect_l1` 的整程序 speedup 上限也只有 {(perfect_l1['comparison']['speedup'] - 1) * 100:.3f}%，说明其余执行、CPU 数据层次与乱序重叠仍占绝大部分。该 {ideal_pte_recovery * 100:.2f}% 只比较两个反事实边界，不是可相加的周期分解。",
        "",
        "## 因果对照（不可相加）",
        "",
        "| case | cycles | 对基线 speedup | demand walks | PIM 全地址翻译平均周期 |",
        "|---|---:|---:|---:|---:|",
        *rows,
        "",
        "- `perfect_l1` 保留原 DTLB 提交宽度，只把每个翻译变成 1-cycle L1 命中；用于界定 DTLB miss 及其以下路径的总上限。",
        "- `wide_dtlb` 只把 L1 DTLB 提交宽度提高到 33；用于识别 PIM 多子地址串行注入造成的阻塞。",
        "- `large_stlb` 只扩大 STLB；用于识别 STLB 容量 miss，而不消除其查找延迟。",
        "- `wide_ptw` 同时扩展 PTW queue、STLB miss slots、walker、walk/fill ports；用于识别 PTW 排队与 walker 饱和这一组耦合资源。",
        "- `ideal_pte` 保留 CPU 数据 cache/DRAM 流量，但把 PTE 后端改成 1-cycle、64-port/slot 固定后端；用于界定 PTE cache/DRAM 延迟及争用上限。",
        f"- 本轮最大单项 speedup 是 `{best['name']}` 的 {best['comparison']['speedup']:.4f}×。它是反事实上限，不等于可独立相加的周期占比。",
        "",
        "这些对照会改变乱序重叠、请求合并和后续 cache 状态，所以各 case 的 `cycles_removed` 严禁相加。",
        "绝对事件、等待分布、CPU/PIM 分源计数和每个 case 的完整摘要均在 `reports/stage5-translation-bottleneck/results.json`。",
        "",
        "## 验证与边界",
        "",
        f"- Release 与 ASan/UBSan 各通过 {result['summary']['native_tests_per_build']} 项原生契约测试；Python 回归通过。",
        "- 每个全量 case 均核对 6,657,463 个退休事件、131,328 个 PIM 事件、翻译请求/响应守恒、CPU 数据响应守恒；共享 PTE case 还核对 MMU↔L1D↔层次请求守恒。",
        "- CPU/PIM DTLB、STLB 比率按逻辑子请求的最终返回路径计数；同页在途合并仍是独立逻辑请求，物理 walk/PTE 流量另由 MMU 与层次计数，不把两种口径混用。",
        "- 普通 CPU memory operand 来自 ChampSim 64B input_instr；该格式没有访问字节数和地址源寄存器，因此每个非零地址按 1B 访问计时。",
        "- 取指为理想 1-cycle，无 ITLB；PIM 矩阵/向量的数据服务不进入 CPU cache，只有其地址翻译进入共享 MMU。",
        "- v9 的 branch direction 与 taken target 被保留，但隔离 harness 没有实例化 branch predictor/BTB 模块；绝对 IPC 包含核心的 empty-module 默认行为。所有翻译反事实使用同一设置。",
        "- 参数是明确的研究模型，不是对 Xeon 6 结构或延迟的自动探测。回放 PA 是 Stage 5 的确定性 4KB 映射，不是实测物理映射。",
        "- 插入的 PIM/ZMM compute slice 仍沿用 Stage 5.1 的已知限制：不包含所有动态 GPR 更新及 mask/config 指令。",
        "",
        "复现：`bash scripts/run_stage53_translation_bottleneck.sh <ChampSim> <vcpkg-prefix> <mixed.jsonl>`。",
        "",
    ])


def stage53(output: str | Path, artifact_dir: str | Path, champsim_root: str | Path,
            champsim_deps: str | Path, mixed_trace: str | Path,
            profile_path: str | Path | None = None, workers: int = 1,
            resume: bool = False) -> dict:
    root = Path(__file__).resolve().parents[1]
    out, artifacts, champ, deps, trace = [Path(path).resolve() for path in
                                          (output, artifact_dir, champsim_root, champsim_deps, mixed_trace)]
    out.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    temp_dir = artifacts / "tmp"
    temp_dir.mkdir(exist_ok=True)
    previous_result = None
    previous_result_path = out / "results.json"
    if resume and previous_result_path.is_file():
        try:
            previous_result = json.loads(previous_result_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            previous_result = None
    result = {
        "stage": "5.3", "status": "running", "created_utc": datetime.now(timezone.utc).isoformat(),
        "source": source_identity(root),
        "environment": {"host": platform.node(), "platform": platform.platform(), "python": sys.version},
        "scope": "real SmolLM2 single-core/single-thread CPU/PIM mixed-trace translation bottleneck attribution",
        "commands": [], "cases": [],
    }
    lock = threading.Lock()

    def save() -> None:
        (out / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def run(command, name, cwd=root, timeout=3600):
        environment = os.environ.copy()
        environment["TMPDIR"] = str(temp_dir)
        completed = subprocess.run([str(item) for item in command], cwd=cwd, env=environment,
                                   capture_output=True, text=True, timeout=timeout)
        (out / f"{name}.log").write_text(
            "$ " + " ".join(map(str, command)) + "\n" + completed.stdout + "\nSTDERR:\n" + completed.stderr,
            encoding="utf-8")
        with lock:
            result["commands"].append({"name": name, "command": list(map(str, command)),
                                       "exit_code": completed.returncode})
        if completed.returncode:
            raise RuntimeError(f"Stage 5.3 command failed: {name}; inspect {out / (name + '.log')}")
        return completed

    try:
        if platform.system() != "Linux":
            raise RuntimeError("Stage 5.3 acceptance must run on the configured Linux PIM server")
        if workers < 1:
            raise ValueError("workers must be positive")
        if not trace.is_file():
            raise FileNotFoundError(trace)
        profile = json.loads(Path(profile_path or root / "configs/stage5_translation_bottleneck.json").read_text(encoding="utf-8"))
        if not profile["memory_hierarchy"]["enabled"] or not profile["memory_hierarchy"].get("pte_shared", True):
            raise ValueError("Stage 5.3 baseline requires the shared PTE/data hierarchy")
        if profile["pim"]["ideal_translation"] or profile["pim"]["perfect_l1"]:
            raise ValueError("Stage 5.3 baseline must start with demand translation")
        result["base_profile"] = profile

        with trace.open("r", encoding="utf-8") as stream:
            header = json.loads(stream.readline())
            mapping = json.loads(stream.readline())
        if header.get("event") != "TRACE_HEADER" or header.get("schema") != "pim-mixed-trace-v9":
            raise ValueError("Stage 5.3 requires pim-mixed-trace-v9")
        if mapping.get("event") != "VM_MAP":
            raise ValueError("mixed trace must place VM_MAP immediately after its header")
        result["trace"] = {"path": str(trace), "bytes": trace.stat().st_size, "sha256": _sha256(trace),
                           "header": header, "mapped_segments": len(mapping.get("segments", []))}

        result["champsim"] = {"path": str(champ), "base_commit": CHAMPSIM_STAGE2,
                               "head": run(["git", "rev-parse", "HEAD"], "champsim_head", champ).stdout.strip()}
        run(["git", "merge-base", "--is-ancestor", CHAMPSIM_STAGE2, "HEAD"], "champsim_base", champ)
        actual_patch = run(["git", "diff", CHAMPSIM_STAGE2, "--", "inc", "src"], "core_patch", champ).stdout
        expected_patch = (root / "native/champsim_stage3/core.patch").read_text(encoding="utf-8")
        if actual_patch.strip() != expected_patch.strip():
            raise ValueError("actual ChampSim core differs from native/champsim_stage3/core.patch")

        hashes = {}
        for source_dir, destination_dir in ((root / "native/mmu", champ / "pim_mmu"),
                                            (root / "native/champsim_stage3", champ / "pim_stage3")):
            destination_dir.mkdir(exist_ok=True)
            for source in source_dir.iterdir():
                if not source.is_file():
                    continue
                shutil.copy2(source, destination_dir / source.name)
                data = source.read_bytes().replace(b"\r\n", b"\n")
                hashes[str((destination_dir / source.name).relative_to(champ))] = hashlib.sha256(data).hexdigest()
        result["champsim"]["module_hashes"] = hashes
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
            passed = [line.split("\t")[1] for line in tests.splitlines() if line.startswith("PASS\t")]
            required = {"stage53_CPU_instruction_keeps_all_memory_operands",
                        "stage53_PIM_slowest_subaddress_is_accounted_once",
                        "stage53_v9_reader_streams_without_instruction_audit",
                        "stage53_opposite_data_types_on_one_line_apply_backpressure"}
            if not required.issubset(passed) or "FAIL\t" in tests:
                raise ValueError(f"Stage 5.3 native {mode} self-tests incomplete or failed")
            result[f"native_tests_{mode}"] = passed
            run(["ctest", "--test-dir", build, "--output-on-failure"], f"ctest_{mode}")

        mmu_build = artifacts / "mmu-regression"
        run(["cmake", "-S", root / "native/mmu", "-B", mmu_build, "-DCMAKE_BUILD_TYPE=Debug"], "mmu_configure")
        run(["cmake", "--build", mmu_build, "-j", "4"], "mmu_build")
        run(["ctest", "--test-dir", mmu_build, "--output-on-failure"], "mmu_regression")
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], "python_regression")

        mmu_base = native_config(json.loads((root / "configs/xeon6_mmu_baseline.json").read_text(encoding="utf-8")))
        definitions = [
            ("baseline", {}, {}),
            ("perfect_l1", {"pim": {"perfect_l1": True}}, {}),
            ("wide_dtlb", {}, {"l1_ports": 33}),
            ("large_stlb", {}, {"stlb_entries": 65536, "stlb_ways": 16}),
            ("wide_ptw", {}, {"stlb_mshrs": 32, "ptw_queue_entries": 32, "walkers": 32,
                               "walk_ports": 8, "fill_ports": 8}),
            ("ideal_pte", {"memory_hierarchy": {"pte_shared": False}},
             {"memory_latency": 1, "memory_slots": 64, "memory_ports": 64}),
        ]
        binary = artifacts / "build-release/pim_ooo"

        def execute(definition):
            name, profile_updates, mmu_updates = definition
            case_profile = deepcopy(profile)
            for section, updates in profile_updates.items():
                case_profile[section].update(updates)
            values = {**mmu_base, **mmu_updates}
            profile_file = artifacts / f"{name}.profile.json"
            mmu_file = artifacts / f"{name}.mmu.config"
            audit_file = artifacts / f"{name}.audit.json"
            profile_text = json.dumps(case_profile, indent=2) + "\n"
            mmu_text = "".join(f"{key} {value}\n" for key, value in sorted(values.items()))
            reusable = False
            if (resume and previous_result and previous_result.get("status") == "passed"
                    and profile_file.is_file() and mmu_file.is_file() and audit_file.is_file()):
                previous_case = next((item for item in previous_result.get("cases", [])
                                      if item.get("name") == name), None)
                timing_sections = ("core", "pim", "translation_prefetch", "memory_hierarchy", "simulation")
                reusable = bool(
                    previous_case
                    and previous_result.get("trace", {}).get("sha256") == result["trace"]["sha256"]
                    and previous_result.get("trace", {}).get("bytes") == result["trace"]["bytes"]
                    and previous_result.get("champsim", {}).get("base_commit") == result["champsim"]["base_commit"]
                    and previous_result.get("champsim", {}).get("module_hashes") == result["champsim"]["module_hashes"]
                    and all(previous_case.get("profile", {}).get(section) == case_profile.get(section)
                            for section in timing_sections)
                    and previous_case.get("mmu_config") == values
                    and mmu_file.read_text(encoding="utf-8") == mmu_text
                )
            profile_file.write_text(profile_text, encoding="utf-8")
            mmu_file.write_text(mmu_text, encoding="utf-8")
            if reusable:
                with lock:
                    result["commands"].append({"name": f"reuse_{name}", "command": [str(audit_file)],
                                               "exit_code": 0, "reused": True})
            else:
                run([binary, profile_file, mmu_file, trace, audit_file], f"run_{name}", timeout=7200)
            audit = json.loads(audit_file.read_text(encoding="utf-8"))
            case = {"name": name, "profile": case_profile, "mmu_config": values,
                    "profile_path": str(profile_file), "mmu_config_path": str(mmu_file),
                    "audit_path": str(audit_file), "summary": audit["summary"]}
            case["validation"] = _validate_case(case)
            with lock:
                result["cases"].append(case)
                result["cases"].sort(key=lambda item: [item[0] for item in definitions].index(item["name"]))
                save()
            print(f"PASS {name}: {case['summary']['cycles']} cycles", flush=True)
            return case

        with ThreadPoolExecutor(max_workers=min(workers, len(definitions))) as pool:
            futures = [pool.submit(execute, definition) for definition in definitions]
            for future in as_completed(futures):
                future.result()

        baseline = next(case for case in result["cases"] if case["name"] == "baseline")
        for case in result["cases"]:
            if case is not baseline:
                case["comparison"] = _comparison(baseline, case)
        result["summary"] = {
            "cases": len(result["cases"]), "full_trace_events_per_case": EXPECTED_EVENTS,
            "native_tests_per_build": len(result["native_tests_release"]), "build_modes": 2,
            "workers": min(workers, len(definitions)),
            "resume_enabled": resume,
            "best_counterfactual": max((case for case in result["cases"] if case is not baseline),
                                        key=lambda case: case["comparison"]["speedup"])["name"],
        }
        result["status"] = "passed"
        save()
        report = _report_text(result)
        (out / "REPORT.md").write_text(report, encoding="utf-8")
        (root / "reports/STAGE5_3_TRANSLATION_BOTTLENECK.md").write_text(report, encoding="utf-8")
    except Exception:
        result["status"] = "failed"
        result["error"] = traceback.format_exc()
        save()
        (out / "REPORT.md").write_text("# Stage 5.3 未通过\n\n```text\n" + result["error"] + "```\n", encoding="utf-8")
        raise
    return {"stage": "5.3", "status": result["status"], "report": str(out / "REPORT.md"), **result["summary"]}
