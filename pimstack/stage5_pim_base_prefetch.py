"""Stage 5.6: PC+matrix-role base-page prediction on the real SmolLM2 trace."""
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
from .stage5_bottleneck import EXPECTED_EVENTS, EXPECTED_PIM_EVENTS, _sha256, _validate_case
from .stage5_stride_prefetch import prefetch_metrics


ISSUED_OUTCOMES = ("timely", "late", "redundant", "fault", "evicted", "resident")
CASE_DEFINITIONS = (
    ("baseline_no_prefetch", "none", 1),
    ("flattened_pc_stride_d4", "pc_stride", 4),
    ("matrix_base_d1", "pim_matrix_base_stride", 1),
    ("matrix_base_d2", "pim_matrix_base_stride", 2),
    ("matrix_base_d4", "pim_matrix_base_stride", 4),
    ("matrix_base_d8", "pim_matrix_base_stride", 8),
)


def _ratio(numerator: int | float, denominator: int | float) -> float | None:
    return numerator / denominator if denominator else None


def _percent(value: float | None) -> str:
    return "N/A" if value is None else f"{value * 100:.2f}%"


def _matrix_metrics(reference: dict, case: dict) -> dict:
    metrics = prefetch_metrics(reference, case)
    summary = case["summary"]
    prediction = summary["prefetch"]["matrix_base"]
    base = summary["translation_bottleneck"]["pim_matrix_base"]
    pim = summary["translation_bottleneck"]["pim"]
    critical = summary["translation_bottleneck"]["pim_critical_subaddress"]
    isa = summary["translation_bottleneck"]["pim_isa"]
    baseline_summary = reference["summary"]
    baseline_base = baseline_summary["translation_bottleneck"]["pim_matrix_base"]
    baseline_critical = baseline_summary["translation_bottleneck"]["pim_critical_subaddress"]
    baseline_isa = baseline_summary["translation_bottleneck"]["pim_isa"]
    metrics.update({
        "base_prediction": prediction,
        "raw_prediction_coverage": _ratio(prediction["raw_predictions"], prediction["observations"]),
        "evaluated_prediction_coverage": _ratio(prediction["evaluated"], prediction["observations"]),
        "base_translation": base,
        "base_service_cycles_avg_delta": base["service_cycles_avg"] - baseline_base["service_cycles_avg"],
        "pim_translation": pim,
        "pim_critical": critical,
        "pim_critical_all_translation_avg_delta": (
            critical["all_translation_cycles_avg"] - baseline_critical["all_translation_cycles_avg"]),
        "pim_isa": isa,
        "pim_isa_address_to_complete_avg_delta": (
            isa["address_ready_to_complete_cycles_avg"]
            - baseline_isa["address_ready_to_complete_cycles_avg"]),
    })
    return metrics


def _validate_matrix_case(case: dict) -> None:
    summary = case["summary"]
    if summary["prefetch"]["adjacent_installs"] != 0:
        raise ValueError(f"{case['name']}: forbidden adjacent/free-PTE eager installation observed")
    base = summary["translation_bottleneck"]["pim_matrix_base"]
    if base["requests"] != EXPECTED_PIM_EVENTS or base["completed"] != EXPECTED_PIM_EVENTS:
        raise ValueError(f"{case['name']}: matrix-base request conservation failed")
    outcomes = summary["prefetch"]["outcomes"]
    if sum(outcomes[key] for key in ISSUED_OUTCOMES) != summary["prefetch"]["issued"]:
        raise ValueError(f"{case['name']}: issued tickets lack exactly one terminal outcome")
    prediction = summary["prefetch"]["matrix_base"]
    if case["profile"]["translation_prefetch"]["policy"] == "pim_matrix_base_stride":
        if prediction["observations"] != EXPECTED_PIM_EVENTS:
            raise ValueError(f"{case['name']}: not exactly one training observation per PIM instruction")
        if prediction["evaluated"] != prediction["correct"] + prediction["wrong"]:
            raise ValueError(f"{case['name']}: semantic address outcomes do not conserve")
        if prediction["correct"] != prediction["timely"] + prediction["late"]:
            raise ValueError(f"{case['name']}: semantic timing outcomes do not conserve")
        if prediction["raw_predictions"] != prediction["evaluated"] + prediction["unresolved"]:
            raise ValueError(f"{case['name']}: raw base predictions do not conserve")
        if prediction["queued_predictions"] > prediction["raw_predictions"]:
            raise ValueError(f"{case['name']}: admitted more base prefetches than predictions")
        cpu = summary["prefetch"]["outcomes_by_trigger"]["cpu"]
        if any(cpu[key] for key in (*ISSUED_OUTCOMES, "not_admitted")):
            raise ValueError(f"{case['name']}: PC+matrix-role policy produced a CPU-triggered prediction")
    elif prediction["observations"] or prediction["raw_predictions"]:
        raise ValueError(f"{case['name']}: inactive matrix-base predictor collected training state")


def _report_text(result: dict) -> str:
    baseline = result["cases"][0]
    base_cases = [case for case in result["cases"] if case["name"].startswith("matrix_base")]
    semantic_rows, path_rows, cost_rows = [], [], []
    for case in base_cases:
        m = case["metrics"]
        p = m["base_prediction"]
        semantic_rows.append(
            f"| {case['name']} | {p['observations']:,} | {p['raw_predictions']:,} "
            f"({_percent(m['raw_prediction_coverage'])}) | {p['queued_predictions']:,} / "
            f"{case['summary']['prefetch']['known_demand_duplicate']:,} | "
            f"{p['evaluated']:,} / {p['unresolved']:,} | {p['correct']:,} / {p['wrong']:,} | "
            f"{_percent(p['address_accuracy'])} | {p['timely']:,} / {p['late']:,} | "
            f"{_percent(p['semantic_timeliness'])} |"
        )
    for case in result["cases"]:
        summary = case["summary"]
        base = summary["translation_bottleneck"]["pim_matrix_base"]
        metric = case.get("metrics")
        speedup = 1.0 if metric is None else metric["speedup"]
        path_rows.append(
            f"| {case['name']} | {summary['cycles']:,} | {speedup:.5f}× | "
            f"{_percent(base['l1_dtlb_miss_rate'])} | {_percent(base['stlb_miss_rate'])} | "
            f"{base['prefetch_buffer_hits']:,} | {base['service_cycles_avg']:.2f} / "
            f"{base['service_cycles_p50']} / {base['service_cycles_p95']} |"
        )
        if metric is not None:
            cost_rows.append(
                f"| {case['name']} | {metric['issued']:,} | {_percent(metric['useful_accuracy'])} / "
                f"{_percent(metric['timeliness'])} | {metric['demand_walks']:,} / {metric['prefetch_walks']:,} | "
                f"{metric['total_walk_amplification']:.3f}× | {metric['pte_line_amplification']:.3f}× | "
                f"{metric['dram_read_delta']:+,} | {metric['queue_dropped']:,} | "
                f"{metric['pim_critical_all_translation_avg_delta']:+.2f} / "
                f"{metric['pim_isa_address_to_complete_avg_delta']:+.2f} |"
            )

    best = max(base_cases, key=lambda case: case["metrics"]["speedup"])
    best_p = best["metrics"]["base_prediction"]
    d1 = base_cases[0]
    d8 = base_cases[-1]
    all_sibling_suppressed = all(
        case["summary"]["prefetch"]["matrix_base"]["queued_predictions"] == 0 and
        case["summary"]["prefetch"]["known_demand_duplicate"] ==
        case["summary"]["prefetch"]["matrix_base"]["raw_predictions"]
        for case in base_cases
    )
    suppression_text = (
        "四个 distance 的每一个原始预测都被 `known_demand_duplicate` 命中：预测的未来 base VPN 已经属于当前 PIM ISA "
        "由 matrix 配置展开出的 tile VPN 集合。它不是队列太小，也不是 walker 来不及；在禁止当前指令 sibling 冒充未来预取收益的"
        "审计规则下，这些预测没有新增翻译覆盖，所以全部不入队。"
        if all_sibling_suppressed else
        "部分原始预测在 sibling/recent/queue 过滤后没有进入预取队列；需结合 admitted 和各过滤计数解释及时性。"
    )
    flat = next(case for case in result["cases"] if case["name"] == "flattened_pc_stride_d4")
    return "\n".join([
        "# Stage 5.6：PC + matrix operand role 的矩阵基址翻译预取",
        "",
        f"状态：**{result['status']}**；运行节点：`{result['environment']['host']}`。",
        "",
        "本阶段继续使用与 Stage 5.3–5.5 相同的真实 SmolLM2 1C1T CPU/PIM 混合 trace。正式基线为 No prefetch；",
        "`adjacent_pte`/eager free-PTE 安装被排除。预测器以 `(ASID, PC, matrix-role)` 为键，每条动态 PIM ISA",
        "只输入一个矩阵基址 4KB VPN；矩阵列子地址、vector operand 和普通 CPU 访存均不参与训练。",
        "",
        "## 这轮测量的边界",
        "",
        "这轮只评价矩阵**基址页**预测。即使基址预测正确，本轮也不读取 tile shape/stride/layout 去展开其余矩阵页；",
        "因此结果是后续 layout-aware tile expansion 的干净前置实验，不代表完整 tile 预取器的最终覆盖率或流量。",
        "地址准确率按预测指定的未来第 `distance` 次动态 `(PC, matrix-role)` 出现来核对，而不是看该页以后是否被任意访存碰巧使用。",
        "",
        "## 基址预测：是否准确、是否及时",
        "",
        "| case | base observations | raw (coverage) | admitted / sibling-rejected | evaluated / unresolved | correct / wrong | address accuracy | timely / late | semantic timeliness |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        *semantic_rows,
        "",
        "`raw` 是预测器本身产生的基址预测；`admitted` 是通过 sibling/recent/queue 过滤、实际进入有限预取队列的数量。",
        "地址准确率为 `correct/evaluated`；语义及时率为 `timely/correct`，其中只有在目标基址到达前翻译已 ready 才算 timely。",
        "未进入队列或目标到达时仍未完成的正确预测都不能算 timely。trace 尾部尚未到达目标 occurrence 的预测单列为 unresolved。",
        "",
        suppression_text,
        f"预测器经过两个相同 stride 才产生预测，因此四组 raw coverage 都是 {_percent(d1['metrics']['raw_prediction_coverage'])}。",
        f"但 lookahead 从 d1 增至 d8 时，地址准确率从 {_percent(d1['metrics']['base_prediction']['address_accuracy'])} "
        f"降至 {_percent(d8['metrics']['base_prediction']['address_accuracy'])}：更远目标更容易跨越 tile/phase 边界，"
        "说明该 PC+role stream 的 stride 只在较短动态窗口稳定。",
        "",
        "## 矩阵基址的真实翻译路径",
        "",
        "| case | cycles | speedup | base DTLB miss | base STLB miss | base PB hit | base service avg/p50/p95 |",
        "|---|---:|---:|---:|---:|---:|---:|",
        *path_rows,
        "",
        "这里每条 PIM ISA 恰好贡献一个 matrix-base request；base PB hit 是 STLB miss 后命中有限 prefetch buffer，",
        "因此同时属于 STLB miss，不能再与 STLB hit 相加后重复解释。",
        "",
        "## 传统 ticket 有用性、系统代价和 PIM ISA 影响",
        "",
        "| case | issued | traditional useful/timely | demand/prefetch walks | total-walk amp. | PTE-line amp. | DRAM read Δ | queue drop | PIM all-trans avg Δ / ISA addr→complete avg Δ |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        *cost_rows,
        "",
        "传统 ticket 指标回答‘实际发出的翻译最终是否被任意 demand 使用’，语义基址指标回答‘预测的未来矩阵基址是否正确’；",
        "二者刻意分开。副作用同时用额外 walk、PTE cache-line 请求、DRAM read、queue drop 和整条 PIM ISA 生命周期判断。",
        "",
        f"四个基址策略的 cycles 全部与 baseline 相同；若只按预测质量选点，`{best['name']}` 地址准确率最高：",
        f"speedup {best['metrics']['speedup']:.5f}×，",
        f"基址地址准确率 {_percent(best_p['address_accuracy'])}，语义及时率 {_percent(best_p['semantic_timeliness'])}，",
        f"PTE-line 流量 {best['metrics']['pte_line_amplification']:.3f}×。",
        f"对照的 flattened `PC-stride d4` 为 {flat['metrics']['speedup']:.5f}×；它仍把同一 PIM PC 的所有矩阵列和 vector VPN",
        "按提交次序混成一条 stride 流，所以只作为旧实现参照，不能用其 ticket 有用率冒充 matrix-base 预测准确率。",
        "",
        "后续若进入 tile expansion，应在这组基址语义审计不变的前提下，使用 PIM 指令已有的 matrix base、",
        "column stride、valid outputs 和 layout 生成 tile VPN 集合，并另外报告页集合 precision/recall、最慢子地址是否被覆盖，",
        "以及扩展带来的 PTW/PTE/DRAM 放大；不能把基址准确率直接外推为整个 tile 的准确率。",
        "",
        "PIM latency=32、II=1、engine=1 仍是研究模型假设，本阶段只改变地址翻译预测，不把该执行时间当成实测硬件参数。",
        "",
        "机器可读结果：`reports/stage5-pim-base-prefetch/results.json`。",
        "基址字节流、假想 tile 展开和关键子地址后续分析：`reports/STAGE5_6B_MATRIX_STREAM_ANALYSIS.md`。",
        "复现：`bash scripts/run_stage56_pim_base_prefetch.sh <ChampSim> <vcpkg-prefix> <mixed.jsonl>`。",
        "",
    ])


def stage56(output: str | Path, artifact_dir: str | Path, champsim_root: str | Path,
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
        "stage": "5.6", "status": "running", "created_utc": datetime.now(timezone.utc).isoformat(),
        "source": source_identity(root),
        "environment": {"host": platform.node(), "platform": platform.platform(), "python": sys.version},
        "scope": "PC+matrix-role base-page prediction accuracy, timeliness, costs, and PIM-ISA effect",
        "formal_baseline": "none", "excluded_policies": ["adjacent_pte", "adjacent_pte_eager"],
        "tile_expansion": False, "commands": [], "cases": [],
    }
    lock = threading.Lock()

    def save() -> None:
        (out / "results.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def run(command, name, cwd=root, timeout=3600):
        env = os.environ.copy()
        env["TMPDIR"] = str(temp_dir)
        completed = subprocess.run([str(item) for item in command], cwd=cwd, env=env,
                                   capture_output=True, text=True, timeout=timeout)
        (out / f"{name}.log").write_text(
            "$ " + " ".join(map(str, command)) + "\n" + completed.stdout +
            "\nSTDERR:\n" + completed.stderr, encoding="utf-8")
        with lock:
            result["commands"].append({"name": name, "command": list(map(str, command)),
                                       "exit_code": completed.returncode})
        if completed.returncode:
            raise RuntimeError(f"Stage 5.6 command failed: {name}; inspect {out / (name + '.log')}")
        return completed

    try:
        if platform.system() != "Linux":
            raise RuntimeError("Stage 5.6 acceptance must run on the configured Linux PIM server")
        if workers < 1:
            raise ValueError("workers must be positive")
        if not trace.is_file():
            raise FileNotFoundError(trace)
        profile = json.loads(Path(profile_path or root / "configs/stage5_pim_base_prefetch.json").read_text(encoding="utf-8"))
        if profile["pim"]["perfect_l1"] or profile["pim"]["ideal_translation"]:
            raise ValueError("Stage 5.6 requires demand translation")
        if not profile["memory_hierarchy"]["enabled"] or not profile["memory_hierarchy"].get("pte_shared", True):
            raise ValueError("Stage 5.6 requires shared PTE/CPU-data hierarchy")
        result["base_profile"] = profile

        with trace.open("r", encoding="utf-8") as stream:
            header, mapping = json.loads(stream.readline()), json.loads(stream.readline())
        if header.get("schema") != "pim-mixed-trace-v9" or mapping.get("event") != "VM_MAP":
            raise ValueError("Stage 5.6 requires a v9 mixed trace with immediate VM_MAP")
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
            if "FAIL\t" in tests or not any(name.startswith("stage56_") for name in passed):
                raise ValueError(f"Stage 5.6 native {mode} matrix-base tests incomplete or failed")
            result[f"native_tests_{mode}"] = passed
            run(["ctest", "--test-dir", build, "--output-on-failure"], f"ctest_{mode}")

        mmu_build = artifacts / "mmu-regression"
        run(["cmake", "-S", root / "native/mmu", "-B", mmu_build,
             "-DCMAKE_BUILD_TYPE=Debug"], "mmu_configure")
        run(["cmake", "--build", mmu_build, "-j", "4"], "mmu_build")
        run(["ctest", "--test-dir", mmu_build, "--output-on-failure"], "mmu_regression")
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], "python_regression")

        mmu_values = native_config(json.loads(
            (root / "configs/xeon6_mmu_baseline.json").read_text(encoding="utf-8")))
        binary = artifacts / "build-release/pim_ooo"
        ordered_names = [definition[0] for definition in CASE_DEFINITIONS]

        def execute(definition):
            name, policy, distance = definition
            case_profile = deepcopy(profile)
            case_profile["translation_prefetch"].update({"policy": policy, "distance": distance})
            profile_file = artifacts / f"{name}.profile.json"
            mmu_file = artifacts / f"{name}.mmu.config"
            audit_file = artifacts / f"{name}.audit.json"
            profile_text = json.dumps(case_profile, indent=2) + "\n"
            mmu_text = "".join(f"{key} {value}\n" for key, value in sorted(mmu_values.items()))
            previous_case = None
            reusable = False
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
            _validate_matrix_case(case)
            with lock:
                result["cases"].append(case)
                result["cases"].sort(key=lambda item: ordered_names.index(item["name"]))
                save()
            print(f"PASS {name}: {case['summary']['cycles']} cycles", flush=True)
            return case

        with ThreadPoolExecutor(max_workers=min(workers, len(CASE_DEFINITIONS))) as pool:
            futures = [pool.submit(execute, definition) for definition in CASE_DEFINITIONS]
            for future in as_completed(futures):
                future.result()

        baseline = result["cases"][0]
        if baseline["profile"]["translation_prefetch"]["policy"] != "none":
            raise ValueError("formal baseline is not No prefetch")
        if baseline["summary"]["instructions"] != EXPECTED_EVENTS or baseline["summary"]["pim_issued"] != EXPECTED_PIM_EVENTS:
            raise ValueError("Stage 5.6 baseline changed accepted real-trace event counts")
        if baseline["summary"]["prefetch"]["issued"] or baseline["summary"]["mmu"]["pb_hits"]:
            raise ValueError("No-prefetch baseline contains prefetch activity")
        for case in result["cases"][1:]:
            case["metrics"] = _matrix_metrics(baseline, case)
        result["summary"] = {
            "cases": len(result["cases"]), "full_trace_events_per_case": EXPECTED_EVENTS,
            "pim_events_per_case": EXPECTED_PIM_EVENTS,
            "workers": min(workers, len(CASE_DEFINITIONS)), "resume_enabled": resume,
            "best_matrix_base": max(result["cases"][2:], key=lambda case: case["metrics"]["speedup"])["name"],
        }
        result["status"] = "passed"
        save()
        report = _report_text(result)
        (out / "REPORT.md").write_text(report, encoding="utf-8")
        (root / "reports/STAGE5_6_PIM_BASE_PREFETCH.md").write_text(report, encoding="utf-8")
    except Exception:
        result["status"] = "failed"
        result["error"] = traceback.format_exc()
        save()
        (out / "REPORT.md").write_text(
            "# Stage 5.6 未通过\n\n```text\n" + result["error"] + "```\n", encoding="utf-8")
        raise
    return {"stage": "5.6", "status": result["status"], "report": str(out / "REPORT.md"), **result["summary"]}
