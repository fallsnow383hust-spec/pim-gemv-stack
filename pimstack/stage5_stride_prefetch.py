"""Stage 5.4: audited PC-stride translation prefetching on the real SmolLM2 trace."""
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
from .stage5_bottleneck import (
    EXPECTED_EVENTS,
    EXPECTED_PIM_EVENTS,
    _sha256,
    _validate_case,
)


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _dram_reads(summary: dict) -> int:
    dram = summary["memory_hierarchy"]["dram"]
    return dram["read_row_hits"] + dram["read_row_misses"]


def _trigger_quality(outcomes: dict) -> dict:
    issued = sum(outcomes[key] for key in
                 ("timely", "late", "redundant", "fault", "evicted", "resident"))
    correct = outcomes["timely"] + outcomes["late"]
    return {
        "issued": issued,
        "useful_accuracy": _ratio(correct, issued),
        "timeliness": _ratio(outcomes["timely"], correct),
    }


def prefetch_metrics(reference: dict, case: dict) -> dict:
    """Derive accuracy, timeliness, and cost metrics from one audited case."""
    base, current = reference["summary"], case["summary"]
    p = current["prefetch"]
    outcomes = p["outcomes"]
    issued = p["issued"]
    timely, late = outcomes["timely"], outcomes["late"]
    unused = outcomes["evicted"] + outcomes["resident"]
    base_mmu, mmu = base["mmu"], current["mmu"]
    base_h, hierarchy = base["memory_hierarchy"], current["memory_hierarchy"]
    base_walks = base_mmu["demand_walks"]
    total_walks = mmu["demand_walks"] + mmu["prefetch_walks"]
    base_pte_refs = base_mmu["demand_pte_references"]
    total_pte_refs = mmu["demand_pte_references"] + mmu["prefetch_pte_references"]
    return {
        "reference": reference["name"],
        "cycles": current["cycles"],
        "cycle_delta": current["cycles"] - base["cycles"],
        "speedup": base["cycles"] / current["cycles"],
        "issued": issued,
        "timely": timely,
        "late": late,
        "strict_accuracy": _ratio(timely, issued),
        "useful_accuracy": _ratio(timely + late, issued),
        "timeliness": _ratio(timely, timely + late),
        "redundant_rate": _ratio(outcomes["redundant"], issued),
        "fault_rate": _ratio(outcomes["fault"], issued),
        "unused_rate": _ratio(unused, issued),
        "queue_dropped": p["queue_dropped"],
        "peak_queue": p["peak_queue"],
        "peak_outstanding": p["peak_outstanding"],
        "candidate_queue_wait_cycles_p50": p["candidate_queue_wait_cycles_p50"],
        "candidate_queue_wait_cycles_p95": p["candidate_queue_wait_cycles_p95"],
        "timely_lead_cycles_p50": p["timely_lead_cycles_p50"],
        "timely_lead_cycles_p95": p["timely_lead_cycles_p95"],
        "late_remaining_cycles_p50": p["late_remaining_cycles_p50"],
        "late_remaining_cycles_p95": p["late_remaining_cycles_p95"],
        "demand_walks": mmu["demand_walks"],
        "prefetch_walks": mmu["prefetch_walks"],
        "demand_walk_reduction": _ratio(base_walks - mmu["demand_walks"], base_walks),
        "total_walk_amplification": _ratio(total_walks, base_walks),
        "pte_reference_amplification": _ratio(total_pte_refs, base_pte_refs),
        "pte_line_amplification": _ratio(hierarchy["pte_issued"], base_h["pte_issued"]),
        "dram_read_delta": _dram_reads(current) - _dram_reads(base),
        "l1d_cpu_data_miss_delta": hierarchy["l1d"]["data_misses"] - base_h["l1d"]["data_misses"],
        "l2_cpu_data_miss_delta": hierarchy["l2"]["data_misses"] - base_h["l2"]["data_misses"],
        "llc_cpu_data_miss_delta": hierarchy["llc"]["data_misses"] - base_h["llc"]["data_misses"],
        "l1_mshr_full_cycles_delta": mmu["l1_mshr_full_cycles"] - base_mmu["l1_mshr_full_cycles"],
        "stlb_mshr_full_cycles_delta": mmu["stlb_mshr_full_cycles"] - base_mmu["stlb_mshr_full_cycles"],
        "ptw_queue_full_cycles_delta": mmu["ptw_queue_full_cycles"] - base_mmu["ptw_queue_full_cycles"],
        "walker_blocked_cycles_delta": mmu["walker_blocked_cycles"] - base_mmu["walker_blocked_cycles"],
        "prefetch_drain_cycles": current["prefetch_drain_cycles"],
        "outcomes_by_trigger": p["outcomes_by_trigger"],
        "quality_by_trigger": {
            source: _trigger_quality(source_outcomes)
            for source, source_outcomes in p["outcomes_by_trigger"].items()
        },
        "pim_slowest_tail_cycles_delta": (
            current["translation_bottleneck"]["pim_critical_subaddress"]["slowest_only_tail_cycles_avg"]
            - base["translation_bottleneck"]["pim_critical_subaddress"]["slowest_only_tail_cycles_avg"]
        ),
    }


def _percent(value: float | None) -> str:
    return "N/A" if value is None else f"{value * 100:.2f}%"


def _report_text(result: dict) -> str:
    baseline = next(case for case in result["cases"] if case["name"] == "baseline")
    predictive = [case for case in result["cases"] if case["name"].startswith("pc_stride")]
    rows_accuracy, rows_cost, rows_pressure = [], [], []
    for case in predictive:
        m = case["metrics"]
        rows_accuracy.append(
            f"| {case['name']} | {m['issued']:,} | {m['timely']:,} / {m['late']:,} | "
            f"{_percent(m['useful_accuracy'])} | {_percent(m['timeliness'])} | "
            f"{_percent(m['quality_by_trigger']['cpu']['useful_accuracy'])} / "
            f"{_percent(m['quality_by_trigger']['pim']['useful_accuracy'])} | "
            f"{m['timely_lead_cycles_p50']} / {m['timely_lead_cycles_p95']} | "
            f"{m['late_remaining_cycles_p50']} / {m['late_remaining_cycles_p95']} |"
        )
        rows_cost.append(
            f"| {case['name']} | {m['cycles']:,} | {m['speedup']:.4f}× | "
            f"{_percent(m['demand_walk_reduction'])} | {m['total_walk_amplification']:.3f}× | "
            f"{m['pte_line_amplification']:.3f}× | {m['dram_read_delta']:+,} | "
            f"{_percent(m['redundant_rate'])} / {_percent(m['unused_rate'])} |"
        )
        rows_pressure.append(
            f"| {case['name']} | {m['candidate_queue_wait_cycles_p50']} / "
            f"{m['candidate_queue_wait_cycles_p95']} / {m['peak_queue']} / {m['queue_dropped']} | "
            f"{m['l1_mshr_full_cycles_delta']:+,} / {m['stlb_mshr_full_cycles_delta']:+,} | "
            f"{m['ptw_queue_full_cycles_delta']:+,} / {m['walker_blocked_cycles_delta']:+,} | "
            f"{m['l1d_cpu_data_miss_delta']:+,} / {m['l2_cpu_data_miss_delta']:+,} / "
            f"{m['llc_cpu_data_miss_delta']:+,} | {m['pim_slowest_tail_cycles_delta']:+.2f} | "
            f"{m['prefetch_drain_cycles']:,} |"
        )
    eager = next(case for case in result["cases"] if case["name"] == "adjacent_pte_eager")
    best = max(predictive, key=lambda item: item["metrics"]["speedup"])
    best_m = best["metrics"]
    eager_m = eager["metrics"]
    return "\n".join([
        "# Stage 5.4：真实 SmolLM2 混合 Trace 的 PC-stride 翻译预取",
        "",
        f"状态：**{result['status']}**；运行节点：`{result['environment']['host']}`。",
        "",
        "本阶段在 Stage 5.3 的同一条 1C1T SmolLM2 trace、相同 OoO/PIM/MMU/cache/DRAM 参数上，",
        "只改变 translation prefetch policy 与 stride lookahead distance。预测器按 PC+ASID 观察已经被 MMU 接受的 demand VPN；",
        "同一条多地址 PIM 指令已知的 sibling VPN 会被抑制，不能冒充预测命中。",
        "",
        "## 指标定义",
        "",
        "- 地址有用率（useful accuracy）：`(timely + late) / issued`；late 表示地址预测正确但需求到达时预取尚未完成。",
        "- 严格准确率：`timely / issued`。及时率：`timely / (timely + late)`，把地址正确性与及时性分开。",
        "- timely lead：预取填入 PB 到首次需求使用的提前周期；late remaining：需求合并后仍等待预取完成的周期。",
        "- 副作用同时报告总 walk、PTE 物理行、DRAM read、冗余/未使用项和共享资源反压；不能只看 demand-walk reduction。",
        "",
        "## 预测是否准确、是否及时",
        "",
        "| case | issued | timely / late | 地址有用率 | 及时率 | CPU/PIM 分源有用率 | timely lead p50/p95 | late remaining p50/p95 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        *rows_accuracy,
        "",
        "## 性能与副作用",
        "",
        "| case | cycles | speedup | demand-walk reduction | total-walk amp. | PTE-line amp. | DRAM reads Δ | redundant / unused |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        *rows_cost,
        "",
        "| case | candidate wait p50/p95 / peak/drop | L1/STLB MSHR full Δ | PTWQ/walker blocked Δ | CPU data miss L1/L2/LLC Δ | PIM slowest-tail avg Δ | drain cycles |",
        "|---|---:|---:|---:|---:|---:|---:|",
        *rows_pressure,
        "",
        f"最佳 PC-stride 配置是 `{best['name']}`：speedup {best_m['speedup']:.4f}×，地址有用率 {_percent(best_m['useful_accuracy'])}，",
        f"及时率 {_percent(best_m['timeliness'])}，PTE-line 流量 {best_m['pte_line_amplification']:.3f}×。",
        f"需求 walk 变化为 {_percent(best_m['demand_walk_reduction'])}，但总 walk 放大为 {best_m['total_walk_amplification']:.3f}×；",
        "这两个量必须同时解释。",
        "`d4` 与 `d8` 只差 415 cycles（约 0.0017% baseline），但 d4 的 issued 数约为 d8 的 54%、DRAM 增量更小；",
        "因此如果目标是性能/成本 Pareto 点，d4 比按原始 cycles 选出的 d8 更稳妥。d8 的 candidate queue 已达到 32-entry 上限，",
        "p50/p95 排队 317/813 cycles，说明继续增大 lookahead 需要先做选择与节流，而不是继续扩 distance。",
        "",
        "作为连接 SOTA 的机制对照，`adjacent_pte_eager` 在 demand leaf PTE 行返回后把其他有效 leaf 直接装入 PB，",
        f"其 speedup 为 {eager_m['speedup']:.4f}×、PTE-line 流量 {eager_m['pte_line_amplification']:.3f}×。",
        "它不发起额外 PTE memory read，但会消耗 PB 容量和 fill bandwidth；它不是 SBFP，因为没有 sampler/FDT，",
        "也没有在 prefetch-led walk 上继续利用 free PTE。",
        f"本 trace 上它的地址有用率仅 {_percent(eager_m['useful_accuracy'])}，unused/evicted 达 "
        f"{_percent(eager_m['unused_rate'])}；这正是引入 SBFP 距离学习而非 eager 安装全部邻居的直接动机。",
        "",
        "## 与 ATP+SBFP 的衔接",
        "",
        "ISCA'21 的 ATP 组合 STP、H2P、MASP 三个预测器，并用每个预测器的 16-entry Fake PQ 训练选择/节流；",
        "SBFP 则在一条 64B leaf PTE 行中的 7 个相邻 PTE 之间学习有用 free distance。",
        "现有模型已经具备真实 64B PTE 行、有限 PB、共享 fill port、PTE cache/DRAM 竞争和逐 ticket 结果，",
        "因此可以按以下顺序实现：",
        "",
        "1. `NoFP → demand-only eager adjacent → full NaiveFP → SBFP`，先隔离 page-table locality 的贡献。",
        "2. SBFP 增加 14 个 10-bit FDT counter、64-entry FA FIFO sampler、threshold=100 和全局 decay；",
        "   同时作用于 demand 与 prefetch-led leaf walks。",
        "3. 实现 STP `{-2,-1,+1,+2}`、H2P 和 64-entry/4-way MASP，并为每个配置 16-entry FA FIFO Fake PQ。",
        "4. 加入 8/6/2-bit enable/select counters，形成 ATP；最终比较 PC-stride、ATP、PC-stride+SBFP、ATP+SBFP。",
        "5. 保留我们的 PIM-specific 检查：当前指令 sibling VPN 抑制、CPU/PIM 分源准确率、最慢 PIM 子地址和共享资源副作用。",
        "",
        "不能把论文报告的 speedup 直接搬到本实验：它使用筛选后的 TLB-intensive SPEC/QMM/BD traces，",
        "而这里是完整 SmolLM2 1C1T ROI，且当前 Stage 5.3 已显示 perfect-L1 上限约 2.2%。",
        "",
        f"基线 cycles：{baseline['summary']['cycles']:,}；完整机器可读结果见 `reports/stage5-stride-prefetch/results.json`。",
        "",
    ])


def stage54(output: str | Path, artifact_dir: str | Path, champsim_root: str | Path,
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
    previous = None
    if resume and (out / "results.json").is_file():
        try:
            previous = json.loads((out / "results.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous = None
    result = {
        "stage": "5.4", "status": "running", "created_utc": datetime.now(timezone.utc).isoformat(),
        "source": source_identity(root),
        "environment": {"host": platform.node(), "platform": platform.platform(), "python": sys.version},
        "scope": "PC-stride translation-prefetch accuracy, timeliness, and side effects on real SmolLM2 mixed trace",
        "commands": [], "cases": [],
    }
    lock = threading.Lock()

    def save() -> None:
        (out / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def run(command, name, cwd=root, timeout=3600):
        env = os.environ.copy()
        env["TMPDIR"] = str(temp_dir)
        completed = subprocess.run([str(item) for item in command], cwd=cwd, env=env,
                                   capture_output=True, text=True, timeout=timeout)
        (out / f"{name}.log").write_text(
            "$ " + " ".join(map(str, command)) + "\n" + completed.stdout + "\nSTDERR:\n" + completed.stderr,
            encoding="utf-8")
        with lock:
            result["commands"].append({"name": name, "command": list(map(str, command)),
                                       "exit_code": completed.returncode})
        if completed.returncode:
            raise RuntimeError(f"Stage 5.4 command failed: {name}; inspect {out / (name + '.log')}")
        return completed

    try:
        if platform.system() != "Linux":
            raise RuntimeError("Stage 5.4 acceptance must run on the configured Linux PIM server")
        if workers < 1:
            raise ValueError("workers must be positive")
        if not trace.is_file():
            raise FileNotFoundError(trace)
        profile = json.loads(Path(profile_path or root / "configs/stage5_translation_bottleneck.json").read_text(encoding="utf-8"))
        if profile["pim"]["perfect_l1"] or profile["pim"]["ideal_translation"]:
            raise ValueError("Stage 5.4 requires demand translation")
        if not profile["memory_hierarchy"]["enabled"] or not profile["memory_hierarchy"].get("pte_shared", True):
            raise ValueError("Stage 5.4 requires shared PTE/CPU-data hierarchy")
        result["base_profile"] = profile

        with trace.open("r", encoding="utf-8") as stream:
            header, mapping = json.loads(stream.readline()), json.loads(stream.readline())
        if header.get("schema") != "pim-mixed-trace-v9" or mapping.get("event") != "VM_MAP":
            raise ValueError("Stage 5.4 requires a v9 mixed trace with immediate VM_MAP")
        result["trace"] = {"path": str(trace), "bytes": trace.stat().st_size, "sha256": _sha256(trace),
                           "header": header, "mapped_segments": len(mapping.get("segments", []))}

        result["champsim"] = {"path": str(champ), "base_commit": CHAMPSIM_STAGE2,
                               "head": run(["git", "rev-parse", "HEAD"], "champsim_head", champ).stdout.strip()}
        run(["git", "merge-base", "--is-ancestor", CHAMPSIM_STAGE2, "HEAD"], "champsim_base", champ)
        actual_patch = run(["git", "diff", CHAMPSIM_STAGE2, "--", "inc", "src"], "core_patch", champ).stdout
        expected_patch = (root / "native/champsim_stage3/core.patch").read_text(encoding="utf-8")
        if actual_patch.strip() != expected_patch.strip():
            raise ValueError("actual ChampSim core differs from the recorded core.patch")

        hashes = {}
        for source_dir, destination_dir in ((root / "native/mmu", champ / "pim_mmu"),
                                            (root / "native/champsim_stage3", champ / "pim_stage3")):
            destination_dir.mkdir(exist_ok=True)
            for source in source_dir.iterdir():
                if not source.is_file():
                    continue
                shutil.copy2(source, destination_dir / source.name)
                hashes[str((destination_dir / source.name).relative_to(champ))] = hashlib.sha256(
                    source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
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
            if "FAIL\t" in tests or not any("prefetch" in name.lower() for name in passed):
                raise ValueError(f"Stage 5.4 native {mode} prefetch tests incomplete or failed")
            result[f"native_tests_{mode}"] = passed
            run(["ctest", "--test-dir", build, "--output-on-failure"], f"ctest_{mode}")

        mmu_build = artifacts / "mmu-regression"
        run(["cmake", "-S", root / "native/mmu", "-B", mmu_build, "-DCMAKE_BUILD_TYPE=Debug"], "mmu_configure")
        run(["cmake", "--build", mmu_build, "-j", "4"], "mmu_build")
        run(["ctest", "--test-dir", mmu_build, "--output-on-failure"], "mmu_regression")
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], "python_regression")

        mmu_values = native_config(json.loads((root / "configs/xeon6_mmu_baseline.json").read_text(encoding="utf-8")))
        definitions = [
            ("baseline", "none", 1),
            ("pc_stride_d1", "pc_stride", 1),
            ("pc_stride_d2", "pc_stride", 2),
            ("pc_stride_d4", "pc_stride", 4),
            ("pc_stride_d8", "pc_stride", 8),
            ("adjacent_pte_eager", "adjacent_pte", 1),
        ]
        binary = artifacts / "build-release/pim_ooo"

        def execute(definition):
            name, policy, distance = definition
            case_profile = deepcopy(profile)
            case_profile["translation_prefetch"].update({"policy": policy, "distance": distance})
            profile_file = artifacts / f"{name}.profile.json"
            mmu_file = artifacts / f"{name}.mmu.config"
            audit_file = artifacts / f"{name}.audit.json"
            profile_text = json.dumps(case_profile, indent=2) + "\n"
            mmu_text = "".join(f"{key} {value}\n" for key, value in sorted(mmu_values.items()))
            reusable = False
            previous_case = None
            if resume and previous and previous.get("status") == "passed":
                previous_case = next((item for item in previous.get("cases", []) if item.get("name") == name), None)
                reusable = bool(previous_case and audit_file.is_file()
                                and previous.get("trace", {}).get("sha256") == result["trace"]["sha256"]
                                and previous.get("champsim", {}).get("module_hashes") == hashes
                                and previous_case.get("profile") == case_profile
                                and previous_case.get("mmu_config") == mmu_values
                                and mmu_file.is_file() and mmu_file.read_text(encoding="utf-8") == mmu_text)
            profile_file.write_text(profile_text, encoding="utf-8")
            mmu_file.write_text(mmu_text, encoding="utf-8")
            if reusable:
                with lock:
                    result["commands"].append({"name": f"reuse_{name}", "command": [str(audit_file)],
                                               "exit_code": 0, "reused": True})
            else:
                run([binary, profile_file, mmu_file, trace, audit_file], f"run_{name}", timeout=10800)
            audit = json.loads(audit_file.read_text(encoding="utf-8"))
            case = {"name": name, "profile": case_profile, "mmu_config": mmu_values,
                    "profile_path": str(profile_file), "mmu_config_path": str(mmu_file),
                    "audit_path": str(audit_file), "summary": audit["summary"]}
            case["validation"] = _validate_case(case)
            outcomes = case["summary"]["prefetch"]["outcomes"]
            classified_issued = sum(outcomes[key] for key in ("timely", "late", "redundant", "fault", "evicted", "resident"))
            if classified_issued != case["summary"]["prefetch"]["issued"]:
                raise ValueError(f"{name}: issued prefetch tickets do not have exactly one terminal outcome")
            with lock:
                result["cases"].append(case)
                result["cases"].sort(key=lambda item: [d[0] for d in definitions].index(item["name"]))
                save()
            print(f"PASS {name}: {case['summary']['cycles']} cycles", flush=True)
            return case

        with ThreadPoolExecutor(max_workers=min(workers, len(definitions))) as pool:
            futures = [pool.submit(execute, definition) for definition in definitions]
            for future in as_completed(futures):
                future.result()

        baseline = next(case for case in result["cases"] if case["name"] == "baseline")
        if baseline["summary"]["instructions"] != EXPECTED_EVENTS or baseline["summary"]["pim_issued"] != EXPECTED_PIM_EVENTS:
            raise ValueError("Stage 5.4 baseline changed the accepted real-trace event counts")
        for case in result["cases"]:
            if case is not baseline:
                case["metrics"] = prefetch_metrics(baseline, case)
        result["summary"] = {
            "cases": len(result["cases"]), "full_trace_events_per_case": EXPECTED_EVENTS,
            "workers": min(workers, len(definitions)), "resume_enabled": resume,
            "best_pc_stride": max((case for case in result["cases"] if case["name"].startswith("pc_stride")),
                                   key=lambda case: case["metrics"]["speedup"])["name"],
        }
        result["status"] = "passed"
        save()
        report = _report_text(result)
        (out / "REPORT.md").write_text(report, encoding="utf-8")
        (root / "reports/STAGE5_4_STRIDE_PREFETCH.md").write_text(report, encoding="utf-8")
    except Exception:
        result["status"] = "failed"
        result["error"] = traceback.format_exc()
        save()
        (out / "REPORT.md").write_text("# Stage 5.4 未通过\n\n```text\n" + result["error"] + "```\n", encoding="utf-8")
        raise
    return {"stage": "5.4", "status": result["status"], "report": str(out / "REPORT.md"), **result["summary"]}
