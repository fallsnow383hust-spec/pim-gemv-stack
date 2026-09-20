"""Stage 5.5: ATP and SBFP on the real SmolLM2 CPU/PIM mixed trace."""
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


OUTCOME_KEYS = ("timely", "late", "redundant", "fault", "evicted", "resident")
CASE_DEFINITIONS = (
    ("baseline_no_prefetch", {"policy": "none", "distance": 4,
                              "atp_enable_init": 0, "atp_select1_init": 0, "atp_select2_init": 0}),
    ("pc_stride_d4", {"policy": "pc_stride", "distance": 4,
                       "atp_enable_init": 0, "atp_select1_init": 0, "atp_select2_init": 0}),
    ("atp_cold", {"policy": "atp", "distance": 4,
                   "atp_enable_init": 0, "atp_select1_init": 0, "atp_select2_init": 0}),
    ("sbfp", {"policy": "sbfp", "distance": 4,
              "atp_enable_init": 0, "atp_select1_init": 0, "atp_select2_init": 0}),
    ("atp_sbfp_cold", {"policy": "atp_sbfp", "distance": 4,
                        "atp_enable_init": 0, "atp_select1_init": 0, "atp_select2_init": 0}),
    ("atp_sbfp_mid", {"policy": "atp_sbfp", "distance": 4,
                       "atp_enable_init": 128, "atp_select1_init": 32, "atp_select2_init": 2}),
)


def _ratio(numerator: int | float, denominator: int | float) -> float | None:
    return numerator / denominator if denominator else None


def _quality(outcomes: dict) -> dict:
    issued = sum(outcomes[key] for key in OUTCOME_KEYS)
    correct = outcomes["timely"] + outcomes["late"]
    return {
        "issued": issued,
        "timely": outcomes["timely"],
        "late": outcomes["late"],
        "useful_accuracy": _ratio(correct, issued),
        "strict_accuracy": _ratio(outcomes["timely"], issued),
        "timeliness": _ratio(outcomes["timely"], correct),
    }


def _normalize_post_stlb_pb(summary: dict) -> None:
    """Make PB hits count as STLB misses for audits made during the lookup-order transition."""
    for name in ("cpu", "pim"):
        source = summary["translation_bottleneck"][name]
        old_conservation = (source["l1_dtlb_hits"] + source["prefetch_buffer_hits"] +
                            source["stlb_hits"] + source["stlb_misses"])
        new_conservation = source["l1_dtlb_hits"] + source["stlb_hits"] + source["stlb_misses"]
        if old_conservation == source["completed"]:
            source["stlb_misses"] += source["prefetch_buffer_hits"]
        elif new_conservation != source["completed"]:
            raise ValueError(f"{name}: translation path counters do not conserve completed requests")
        accesses = source["stlb_hits"] + source["stlb_misses"]
        source["stlb_miss_rate"] = source["stlb_misses"] / accesses if accesses else 0.0


def _pim_metrics(reference: dict, case: dict) -> dict:
    base = reference["summary"]
    current = case["summary"]
    metrics = prefetch_metrics(reference, case)
    bottleneck = current["translation_bottleneck"]
    base_bottleneck = base["translation_bottleneck"]
    pim = bottleneck["pim"]
    base_pim = base_bottleneck["pim"]
    critical = bottleneck["pim_critical_subaddress"]
    base_critical = base_bottleneck["pim_critical_subaddress"]
    isa = bottleneck["pim_isa"]
    base_isa = base_bottleneck["pim_isa"]
    mmu = current["mmu"]
    base_mmu = base["mmu"]
    hierarchy = current["memory_hierarchy"]
    prefetch = current["prefetch"]
    metrics.update({
        "pim_quality": _quality(prefetch["outcomes_by_trigger"]["pim"]),
        "cpu_quality": _quality(prefetch["outcomes_by_trigger"]["cpu"]),
        "outcomes_by_source": prefetch["outcomes_by_source"],
        "pim_dtlb_misses": pim["l1_dtlb_misses"],
        "pim_dtlb_miss_rate": pim["l1_dtlb_miss_rate"],
        "pim_stlb_misses": pim["stlb_misses"],
        "pim_stlb_miss_rate": pim["stlb_miss_rate"],
        "pim_pb_hits": pim["prefetch_buffer_hits"],
        "pim_service_cycles_avg": pim["service_cycles_avg"],
        "pim_service_cycles_avg_delta": pim["service_cycles_avg"] - base_pim["service_cycles_avg"],
        "pim_service_cycles_max": pim["service_cycles_max"],
        "pim_critical_path_counts": critical["path_counts"],
        "pim_critical_all_translation_avg": critical["all_translation_cycles_avg"],
        "pim_critical_all_translation_avg_delta": (
            critical["all_translation_cycles_avg"] - base_critical["all_translation_cycles_avg"]),
        "pim_critical_all_translation_p95": critical["all_translation_cycles_p95"],
        "pim_critical_service_avg": critical["service_cycles_avg"],
        "pim_critical_service_p95": critical["service_cycles_p95"],
        "pim_slowest_tail_avg": critical["slowest_only_tail_cycles_avg"],
        "pim_slowest_tail_p95": critical["slowest_only_tail_cycles_p95"],
        "pim_isa_address_to_complete_avg": isa["address_ready_to_complete_cycles_avg"],
        "pim_isa_address_to_complete_avg_delta": (
            isa["address_ready_to_complete_cycles_avg"] - base_isa["address_ready_to_complete_cycles_avg"]),
        "pim_isa_address_to_complete_p95": isa["address_ready_to_complete_cycles_p95"],
        "pim_isa_translation_to_issue_avg": isa["translations_done_to_issue_cycles_avg"],
        "pim_isa_translation_to_complete_avg": isa["translations_done_to_complete_cycles_avg"],
        "ptw_admission_wait_avg": mmu["ptw_admission_wait_cycles_avg"],
        "ptw_admission_wait_p95": mmu["ptw_admission_wait_cycles_p95"],
        "ptw_queue_wait_avg": mmu["ptw_queue_wait_cycles_avg"],
        "ptw_queue_wait_p95": mmu["ptw_queue_wait_cycles_p95"],
        "walk_service_avg": mmu["walk_service_cycles_avg"],
        "walk_service_p95": mmu["walk_service_cycles_p95"],
        "walker_saturated_cycles": mmu["walker_saturated_cycles"],
        "walker_saturated_cycles_delta": mmu["walker_saturated_cycles"] - base_mmu["walker_saturated_cycles"],
        "pte_latency_avg": hierarchy["pte_latency_avg"],
        "pte_latency_p95": hierarchy["pte_latency_p95"],
        "atp": prefetch["atp"],
        "sbfp": prefetch["sbfp"],
    })
    return metrics


def _percent(value: float | None) -> str:
    return "N/A" if value is None else f"{value * 100:.2f}%"


def _report_text(result: dict) -> str:
    baseline = result["cases"][0]
    evaluated = result["cases"][1:]
    best = max(evaluated, key=lambda item: item["metrics"]["speedup"])
    translation_rows, quality_rows, latency_rows, state_rows = [], [], [], []
    for case in result["cases"]:
        summary = case["summary"]
        bottleneck = summary["translation_bottleneck"]
        pim = bottleneck["pim"]
        critical = bottleneck["pim_critical_subaddress"]
        isa = bottleneck["pim_isa"]
        if case is baseline:
            speedup = 1.0
            pim_quality = {"issued": 0, "useful_accuracy": None, "timeliness": None}
        else:
            speedup = case["metrics"]["speedup"]
            pim_quality = case["metrics"]["pim_quality"]
        translation_rows.append(
            f"| {case['name']} | {summary['cycles']:,} | {speedup:.4f}× | "
            f"{_percent(pim['l1_dtlb_miss_rate'])} | {_percent(pim['stlb_miss_rate'])} | "
            f"{pim['prefetch_buffer_hits']:,} | {pim['service_cycles_avg']:.2f} | "
            f"{critical['all_translation_cycles_avg']:.2f} / {critical['all_translation_cycles_p95']} | "
            f"{critical['slowest_only_tail_cycles_avg']:.2f} / {critical['slowest_only_tail_cycles_p95']} | "
            f"{isa['address_ready_to_complete_cycles_avg']:.2f} / {isa['address_ready_to_complete_cycles_p95']} |"
        )
        quality_rows.append(
            f"| {case['name']} | {summary['prefetch']['issued']:,} | {pim_quality['issued']:,} | "
            f"{_percent(pim_quality['useful_accuracy'])} | {_percent(pim_quality['timeliness'])} | "
            f"{_percent(summary['prefetch']['useful_accuracy'])} | {_percent(summary['prefetch']['timeliness'])} | "
            f"{summary['prefetch']['queue_dropped']:,} |"
        )
        mmu, hierarchy = summary["mmu"], summary["memory_hierarchy"]
        side = case.get("metrics", {"total_walk_amplification": 1.0,
                                    "pte_line_amplification": 1.0, "dram_read_delta": 0})
        latency_rows.append(
            f"| {case['name']} | {mmu['demand_walks']:,} / {mmu['prefetch_walks']:,} | "
            f"{side['total_walk_amplification']:.3f}× / {side['pte_line_amplification']:.3f}× / "
            f"{side['dram_read_delta']:+,} | "
            f"{mmu['ptw_admission_wait_cycles_avg']:.2f}/{mmu['ptw_admission_wait_cycles_p95']} | "
            f"{mmu['ptw_queue_wait_cycles_avg']:.2f}/{mmu['ptw_queue_wait_cycles_p95']} | "
            f"{mmu['walk_service_cycles_avg']:.2f}/{mmu['walk_service_cycles_p95']} | "
            f"{hierarchy['pte_latency_avg']:.2f}/{hierarchy['pte_latency_p95']} | "
            f"{mmu['walker_saturated_cycles']:,} |"
        )
        atp, sbfp = summary["prefetch"]["atp"], summary["prefetch"]["sbfp"]
        state_rows.append(
            f"| {case['name']} | {atp['enabled']:,}/{atp['disabled']:,} | "
            f"{list(atp['selected'])} | {list(atp['fpq_hits'])} | "
            f"{atp['final_enable_counter']}/{atp['final_select1_counter']}/{atp['final_select2_counter']} | "
            f"{sbfp['free_considered']:,} | {sbfp['to_sampler']:,}/{sbfp['to_pq']:,} | "
            f"{sbfp['sampler_hits']:,}/{sbfp['pq_hits']:,} |"
        )

    best_m = best["metrics"]
    cold = next(case for case in result["cases"] if case["name"] == "atp_sbfp_cold")["metrics"]
    mid = next(case for case in result["cases"] if case["name"] == "atp_sbfp_mid")["metrics"]
    return "\n".join([
        "# Stage 5.5：ATP + SBFP 对 PIM ISA 地址翻译的影响",
        "",
        f"状态：**{result['status']}**；运行节点：`{result['environment']['host']}`。",
        "",
        "本阶段使用与 Stage 5.3/5.4 相同的真实 3.99GB SmolLM2 1C1T CPU/PIM 混合 trace。",
        "正式基线是 `baseline_no_prefetch`（No prefetch）；`adjacent_pte_eager` 被明确排除，所有 case 的",
        "`adjacent_installs` 都必须为 0。PC-stride d4 仅作为已知参考点，新增机制是 ATP、SBFP 和 ATP+SBFP。",
        "",
        "ATP 只在真实 demand STLB miss 上训练：H2P、MASP、STP 各有 16-entry FA FIFO Fake PQ，",
        "8/6/2-bit counters 完成 enable/select。SBFP 使用 14 个 10-bit FDT、threshold=100 和 64-entry FA FIFO sampler；",
        "同一 PIM ISA 已知的 sibling VPN 在真实 PQ、Fake PQ 和 sampler 输入前均被抑制。",
        "",
        "## PIM ISA 主结果",
        "",
        "| case | cycles | speedup | PIM DTLB miss | PIM STLB miss | PIM PB hit | PIM addr service avg | critical all-trans avg/p95 | slowest-tail avg/p95 | PIM ISA addr-ready→complete avg/p95 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        *translation_rows,
        "",
        "PIM PB hit 是 demand STLB miss 后由真实 PQ 命中的数量；critical all-trans 覆盖一条 PIM ISA 的全部子地址，",
        "因此 ATP/SBFP 的直接作用是把 STLB miss 后的 PTW 转成 PQ hit，而不是把该次访问改写成 STLB hit；",
        "slowest-tail 单独衡量最慢子地址比次慢地址多阻塞多久。`addr-ready→complete` 是整条 PIM ISA 从地址可发起到执行完成的生命周期，",
        "因此不会把某个平均地址延迟误当成 ISA 级收益。",
        "",
        "## 预测准确、及时与副作用",
        "",
        "| case | total issued | PIM-trigger issued | PIM useful accuracy | PIM timeliness | total useful accuracy | total timeliness | queue drop |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        *quality_rows,
        "",
        "| case | demand/prefetch walks | total-walk/PTE-line amp./DRAM-read Δ | PTW admission avg/p95 | PTWQ wait avg/p95 | walker service avg/p95 | PTE hierarchy avg/p95 | walker saturated cycles |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        *latency_rows,
        "",
        "预测正确性用 `(timely+late)/issued`；及时性用 `timely/(timely+late)`。副作用以额外 prefetch walk、",
        "PTE cache/DRAM 延迟、PTW Queue 等待和 walker 饱和共同判断，不能只报告 demand walk 减少。",
        "",
        "## ATP/SBFP 内部状态",
        "",
        "| case | ATP enable/disable | selected H2P/MASP/STP | FPQ hit H2P/MASP/STP | final C0/C1/C2 | SBFP free | sampler/PQ inserts | sampler/PQ hits |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        *state_rows,
        "",
        f"按程序 cycles，最佳非基线 case 是 `{best['name']}`：speedup {best_m['speedup']:.4f}×；",
        f"其 PIM 平均地址服务延迟相对基线变化 {best_m['pim_service_cycles_avg_delta']:+.2f} cycles，",
        f"PIM 最慢子地址的 all-translation 平均变化 {best_m['pim_critical_all_translation_avg_delta']:+.2f} cycles，",
        f"整条 PIM ISA `addr-ready→complete` 平均变化 {best_m['pim_isa_address_to_complete_avg_delta']:+.2f} cycles。",
        f"代价是其 total walk 仍为基线的 {best_m['total_walk_amplification']:.3f}×、PTE-line 流量放大到 "
        f"{best_m['pte_line_amplification']:.3f}×；因此它是性能最佳点，不是流量最佳点。",
        "",
        f"`sbfp` 把 demand walk 降低 {_percent(result['cases'][3]['metrics']['demand_walk_reduction'])}，且不产生额外 prefetch walk；",
        f"但程序 speedup 只有 {result['cases'][3]['metrics']['speedup']:.4f}×。它把容易命中的同 PTE-line walk 消除后，",
        f"剩余 walk 的 service/PTE 平均延迟反而升到 {result['cases'][3]['metrics']['walk_service_avg']:.2f}/"
        f"{result['cases'][3]['metrics']['pte_latency_avg']:.2f} cycles；这是剩余样本更难的构成变化，不能误读为 SBFP 增加了 PTE 请求。",
        f"事实上其 total-walk 与 PTE-line 流量分别是基线的 {result['cases'][3]['metrics']['total_walk_amplification']:.3f}×/"
        f"{result['cases'][3]['metrics']['pte_line_amplification']:.3f}×。",
        "",
        f"`atp_cold` 仅有 {result['cases'][2]['summary']['prefetch']['atp']['enabled']:,} 次 enabled、"
        f"{result['cases'][2]['summary']['prefetch']['atp']['disabled']:,} 次 disabled，因此 cycles 与 baseline 完全相同；",
        "这说明不能只说“加入 ATP”，必须同时报告 Fake-PQ 命中、enable 状态与 counter 初值。",
        "",
        f"ATP+SBFP 初始化敏感性：cold-zero speedup {cold['speedup']:.4f}×，midpoint speedup {mid['speedup']:.4f}×；",
        f"两者 cycles 相差 {abs(cold['cycles'] - mid['cycles']):,}。论文未明确给出 counter 初值，",
        "因此主结论不能只选更有利的初始化；两组结果都保留在 results.json。",
        "",
        "PIM 后端 latency=32、II=1、engine=1 仍是研究假设；这轮只改变地址翻译预取器，",
        "不能把该假设当作已测得的硬件参数。PIM execution-latency 敏感性应作为独立实验，不与本轮预取机制归因混合。",
        "",
        "论文机制来源：Veselý et al., *Exploiting Page Table Locality for Agile TLB Prefetching*, ISCA 2021。",
        "完整机器可读结果：`reports/stage5-atp-sbfp/results.json`。",
        "复现：`bash scripts/run_stage55_atp_sbfp.sh <ChampSim> <vcpkg-prefix> <mixed.jsonl>`。",
        "",
    ])


def stage55(output: str | Path, artifact_dir: str | Path, champsim_root: str | Path,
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
        "stage": "5.5", "status": "running", "created_utc": datetime.now(timezone.utc).isoformat(),
        "source": source_identity(root),
        "environment": {"host": platform.node(), "platform": platform.platform(), "python": sys.version},
        "scope": "ATP/SBFP accuracy, timeliness, translation latency and side effects with PIM-ISA focus",
        "formal_baseline": "none", "excluded_policies": ["adjacent_pte", "adjacent_pte_eager"],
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
            raise RuntimeError(f"Stage 5.5 command failed: {name}; inspect {out / (name + '.log')}")
        return completed

    try:
        if platform.system() != "Linux":
            raise RuntimeError("Stage 5.5 acceptance must run on the configured Linux PIM server")
        if workers < 1:
            raise ValueError("workers must be positive")
        if not trace.is_file():
            raise FileNotFoundError(trace)
        profile = json.loads(Path(profile_path or root / "configs/stage5_atp_sbfp.json").read_text(encoding="utf-8"))
        if profile["pim"]["perfect_l1"] or profile["pim"]["ideal_translation"]:
            raise ValueError("Stage 5.5 requires demand translation")
        if not profile["memory_hierarchy"]["enabled"] or not profile["memory_hierarchy"].get("pte_shared", True):
            raise ValueError("Stage 5.5 requires shared PTE/CPU-data hierarchy")
        result["base_profile"] = profile

        with trace.open("r", encoding="utf-8") as stream:
            header, mapping = json.loads(stream.readline()), json.loads(stream.readline())
        if header.get("schema") != "pim-mixed-trace-v9" or mapping.get("event") != "VM_MAP":
            raise ValueError("Stage 5.5 requires a v9 mixed trace with immediate VM_MAP")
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
            if "FAIL\t" in tests or not any(name.startswith("stage55_") for name in passed):
                raise ValueError(f"Stage 5.5 native {mode} ATP/SBFP tests incomplete or failed")
            result[f"native_tests_{mode}"] = passed
            run(["ctest", "--test-dir", build, "--output-on-failure"], f"ctest_{mode}")

        mmu_build = artifacts / "mmu-regression"
        run(["cmake", "-S", root / "native/mmu", "-B", mmu_build, "-DCMAKE_BUILD_TYPE=Debug"], "mmu_configure")
        run(["cmake", "--build", mmu_build, "-j", "4"], "mmu_build")
        run(["ctest", "--test-dir", mmu_build, "--output-on-failure"], "mmu_regression")
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], "python_regression")

        mmu_values = native_config(json.loads((root / "configs/xeon6_mmu_baseline.json").read_text(encoding="utf-8")))
        binary = artifacts / "build-release/pim_ooo"
        ordered_names = [definition[0] for definition in CASE_DEFINITIONS]

        def execute(definition):
            name, overrides = definition
            case_profile = deepcopy(profile)
            case_profile["translation_prefetch"].update(overrides)
            if case_profile["translation_prefetch"]["policy"] == "adjacent_pte":
                raise ValueError("adjacent_pte is forbidden in Stage 5.5")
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
            summary = deepcopy(audit["summary"])
            _normalize_post_stlb_pb(summary)
            case = {"name": name, "profile": case_profile, "mmu_config": mmu_values,
                    "profile_path": str(profile_file), "mmu_config_path": str(mmu_file),
                    "audit_path": str(audit_file), "summary": summary}
            case["validation"] = _validate_case(case)
            summary_prefetch = case["summary"]["prefetch"]
            outcomes = summary_prefetch["outcomes"]
            classified = sum(outcomes[key] for key in OUTCOME_KEYS)
            if classified != summary_prefetch["issued"]:
                raise ValueError(f"{name}: issued tickets do not have exactly one terminal outcome")
            if summary_prefetch["adjacent_installs"] != 0:
                raise ValueError(f"{name}: forbidden adjacent_pte eager installation observed")
            if case["summary"]["translation_bottleneck"]["pim_isa"]["completed"] != EXPECTED_PIM_EVENTS:
                raise ValueError(f"{name}: PIM ISA lifecycle count changed")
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
            raise ValueError("Stage 5.5 baseline changed accepted real-trace event counts")
        if baseline["summary"]["prefetch"]["issued"] or baseline["summary"]["mmu"]["pb_hits"]:
            raise ValueError("No-prefetch baseline contains prefetch activity")
        for case in result["cases"][1:]:
            case["metrics"] = _pim_metrics(baseline, case)
        result["summary"] = {
            "cases": len(result["cases"]), "full_trace_events_per_case": EXPECTED_EVENTS,
            "pim_events_per_case": EXPECTED_PIM_EVENTS,
            "workers": min(workers, len(CASE_DEFINITIONS)), "resume_enabled": resume,
            "best_case": max(result["cases"][1:], key=lambda case: case["metrics"]["speedup"])["name"],
        }
        result["status"] = "passed"
        save()
        report = _report_text(result)
        (out / "REPORT.md").write_text(report, encoding="utf-8")
        (root / "reports/STAGE5_5_ATP_SBFP.md").write_text(report, encoding="utf-8")
    except Exception:
        result["status"] = "failed"
        result["error"] = traceback.format_exc()
        save()
        (out / "REPORT.md").write_text("# Stage 5.5 未通过\n\n```text\n" + result["error"] + "```\n", encoding="utf-8")
        raise
    return {"stage": "5.5", "status": result["status"], "report": str(out / "REPORT.md"), **result["summary"]}
