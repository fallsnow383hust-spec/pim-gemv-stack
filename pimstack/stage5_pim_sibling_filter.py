"""Stage 5.7: paired current-PIM-footprint suppression ablation."""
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
from .stage5_atp_sbfp import OUTCOME_KEYS, _normalize_post_stlb_pb, _pim_metrics, _quality
from .stage5_bottleneck import EXPECTED_EVENTS, EXPECTED_PIM_EVENTS, _sha256, _validate_case


EXPECTED_TRACE_SHA256 = "553db5719e54831d76c16ab247f1ddca4c287f202f4af953ac144418b1b14de5"
EXPECTED_TRACE_BYTES = 3_990_211_226
PAIRS = ("atp_cold", "sbfp", "atp_sbfp_cold", "atp_sbfp_mid", "pc_stride_d4")
TARGET_GROUPS = ("cpu_trigger", "pim_known_instruction_page", "pim_outside_instruction_page")
CONSUMER_GROUPS = ("same_pim_instruction", "other_pim_instruction", "cpu")
HISTORICAL_CYCLES = {"baseline_no_prefetch": 24_802_314, "atp_cold": 24_802_314,
                     "sbfp": 24_788_857, "atp_sbfp_cold": 24_765_716,
                     "atp_sbfp_mid": 24_770_159, "pc_stride_d4": 24_682_131}


def _overrides(name: str, suppress: bool) -> dict:
    policy = {"atp_cold": "atp", "atp_sbfp_cold": "atp_sbfp",
              "atp_sbfp_mid": "atp_sbfp", "pc_stride_d4": "pc_stride"}.get(name, name)
    mid = name == "atp_sbfp_mid"
    return {"policy": policy, "distance": 4, "suppress_known_pim_pages": suppress,
            "atp_enable_init": 128 if mid else 0, "atp_select1_init": 32 if mid else 0,
            "atp_select2_init": 2 if mid else 0}


CASE_DEFINITIONS = (("baseline_no_prefetch", _overrides("none", True)),) + tuple(
    (f"{name}_filter_{'on' if suppress else 'off'}", _overrides(name, suppress))
    for name in PAIRS for suppress in (True, False))
EXECUTION_ORDER = ("atp_sbfp_cold_filter_off", "atp_sbfp_mid_filter_off", "baseline_no_prefetch") + tuple(
    name for name, _ in CASE_DEFINITIONS
    if name not in ("atp_sbfp_cold_filter_off", "atp_sbfp_mid_filter_off", "baseline_no_prefetch"))


def _json_hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _case_fingerprint(provenance: dict, profile: dict, mmu_config: dict) -> str:
    return _json_hash({"provenance": provenance, "profile": profile, "mmu_config": mmu_config})


def _can_reuse(prior: dict | None, fingerprint: str, audit_path: Path,
               profile_path: Path, mmu_path: Path, profile_text: str, mmu_text: str) -> bool:
    return bool(prior and prior.get("fingerprint") == fingerprint and
                prior.get("validation", {}).get("status") == "passed" and audit_path.is_file() and
                prior.get("audit_sha256") == _sha256(audit_path) and profile_path.is_file() and
                profile_path.read_text(encoding="utf-8") == profile_text and mmu_path.is_file() and
                mmu_path.read_text(encoding="utf-8") == mmu_text)


def _validate_pairs(cases: list[dict]) -> None:
    by_name = {case["name"]: case for case in cases}
    if len(by_name) != len(CASE_DEFINITIONS) or set(by_name) != {name for name, _ in CASE_DEFINITIONS}:
        raise ValueError("Stage 5.7 requires exactly the baseline and five on/off pairs")
    for name in PAIRS:
        on, off = (by_name[f"{name}_filter_{state}"] for state in ("on", "off"))
        on_profile, off_profile = deepcopy(on["profile"]), deepcopy(off["profile"])
        if on_profile["translation_prefetch"].pop("suppress_known_pim_pages") is not True:
            raise ValueError(f"{name}: on case does not enable suppression")
        if off_profile["translation_prefetch"].pop("suppress_known_pim_pages") is not False:
            raise ValueError(f"{name}: off case does not disable suppression")
        if on_profile != off_profile or on["mmu_config"] != off["mmu_config"]:
            raise ValueError(f"{name}: paired timing inputs differ beyond the suppression switch")


def _validate_prefetch(case: dict) -> dict:
    p = case["summary"]["prefetch"]
    expected = case["profile"]["translation_prefetch"]["suppress_known_pim_pages"]
    if p["suppress_known_pim_pages"] is not expected:
        raise ValueError(f"{case['name']}: native summary did not honor the filter switch")
    if p["adjacent_installs"]:
        raise ValueError(f"{case['name']}: forbidden adjacent eager installation")
    if sum(p["outcomes"][key] for key in OUTCOME_KEYS) != p["issued"]:
        raise ValueError("issued tickets lack exactly one terminal outcome")
    for category in ("outcomes_by_trigger", "outcomes_by_source", "outcomes_by_target_footprint"):
        for outcome in OUTCOME_KEYS:
            if sum(group[outcome] for group in p[category].values()) != p["outcomes"][outcome]:
                raise ValueError(f"{case['name']}: {category} does not conserve {outcome}")
    if set(p["outcomes_by_target_footprint"]) != set(TARGET_GROUPS):
        raise ValueError("unexpected target footprint groups")
    for group in TARGET_GROUPS:
        if sum(p["outcomes_by_target_footprint"][group][key] for key in OUTCOME_KEYS) != p["issued_by_target_footprint"][group]:
            raise ValueError(f"{group}: issued and outcome cohort disagree")
    if expected and p["issued_by_target_footprint"]["pim_known_instruction_page"]:
        raise ValueError("filter-on issued a current-PIM-footprint ticket")
    for group in CONSUMER_GROUPS:
        for outcome in ("timely", "late"):
            count = p["useful_by_consumer"][group][outcome]
            if not 0 <= count <= p["outcomes"][outcome]:
                raise ValueError(f"{group}: invalid nonexclusive consumer count")
    return {"status": "passed", "outcome_conservation": True, "cohort_conservation": True,
            "consumer_groups_nonexclusive": True}


def _paired_metrics(on: dict, off: dict) -> dict:
    """Deltas use off minus on; speedup above one means filter-off is faster."""
    a, b = on["metrics"], off["metrics"]
    keys = ("cycles", "pim_service_cycles_avg", "pim_critical_all_translation_avg",
            "pim_critical_all_translation_p95", "pim_slowest_tail_avg", "pim_slowest_tail_p95",
            "pim_isa_address_to_complete_avg", "pim_isa_address_to_complete_p95",
            "pim_isa_translation_to_issue_avg", "pim_pb_hits", "pim_dtlb_misses", "pim_stlb_misses",
            "issued", "timely", "late", "demand_walks", "prefetch_walks", "queue_dropped",
            "ptw_admission_wait_avg", "ptw_queue_wait_avg", "walk_service_avg", "pte_latency_avg",
            "walker_saturated_cycles", "peak_queue", "peak_outstanding")
    delta = {key: b[key] - a[key] for key in keys}
    for key in ("dram_read_delta", "l1d_cpu_data_miss_delta", "l2_cpu_data_miss_delta",
                "llc_cpu_data_miss_delta", "l1_mshr_full_cycles_delta", "stlb_mshr_full_cycles_delta",
                "ptw_queue_full_cycles_delta", "walker_blocked_cycles_delta"):
        delta[key.removesuffix("_delta")] = b[key] - a[key]
    ah, bh = on["summary"]["memory_hierarchy"], off["summary"]["memory_hierarchy"]
    delta["pte_line_requests"] = bh["pte_issued"] - ah["pte_issued"]
    delta["total_walks"] = b["demand_walks"] + b["prefetch_walks"] - a["demand_walks"] - a["prefetch_walks"]
    return {"on": on["name"], "off": off["name"], "delta_direction": "off-minus-on",
            "speedup_off_vs_on": a["cycles"] / b["cycles"],
            "cycle_reduction_fraction": (a["cycles"] - b["cycles"]) / a["cycles"],
            "deltas": delta}


def _percent(value: float | None) -> str:
    return "N/A" if value is None else f"{value * 100:.2f}%"


def _report_text(result: dict) -> str:
    lines = ["# Stage 5.7：当前 PIM 指令页面过滤开关对照", "",
             f"状态：**{result['status']}**；运行节点：`{result['environment']['host']}`。", "",
             "同一条真实 SmolLM2 CPU/PIM 混合 trace、同一二进制和所有时序参数，比较五组预取器的过滤开关。",
             "`filter_on` 保留旧规则：当前 PIM 指令地址列表中的页在真实 PQ、ATP Fake PQ 和 SBFP sampler 输入前被抑制。",
             "`filter_off` 只解除这项规则；近期候选去重、MMU 正常查找/合并、队列预算与仲裁保持不变。",
             "知道页面将被访问并不代表翻译已完成；本实验允许这些页面竞争提前翻译机会，同时测量资源代价。",
             "正式基线无翻译预取，全部 case 的 adjacent eager installs 均须为零。", "",
             "## 开关的成对影响", "",
             "所有 Δ 为 off−on；speedup=on cycles/off cycles，超过 1 表示关闭过滤更快。", "",
             "| 预取器 | off/on speedup | 程序 cycles Δ | PIM 地址平均延迟 Δ | PIM 全部翻译 avg Δ | PIM ISA 完成 avg Δ | demand/prefetch walk Δ | PTE 请求 Δ | DRAM 读 Δ |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, pair in result["pairs"].items():
        d = pair["deltas"]
        lines.append(f"| {name} | {pair['speedup_off_vs_on']:.6f}× | {d['cycles']:+,} | "
                     f"{d['pim_service_cycles_avg']:+.2f} | {d['pim_critical_all_translation_avg']:+.2f} | "
                     f"{d['pim_isa_address_to_complete_avg']:+.2f} | {d['demand_walks']:+,}/{d['prefetch_walks']:+,} | "
                     f"{d['pte_line_requests']:+,} | {d['dram_read']:+,} |")
    lines += ["", "## PIM ISA 翻译与完成延迟", "",
              "延迟单位为 cycles；STLB miss rate 的分母是实际 STLB 访问，PB 位于 STLB 之后。", "",
              "| case | cycles | vs 无预取 | DTLB/STLB miss | PB hits | 单地址 avg | 全部翻译 avg/p95 | 最慢独占尾部 avg/p95 | ISA 地址就绪→完成 avg/p95 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for c in result["cases"]:
        m = c["metrics"]
        lines.append(f"| {c['name']} | {m['cycles']:,} | {m['speedup']:.6f}× | "
                     f"{_percent(m['pim_dtlb_miss_rate'])}/{_percent(m['pim_stlb_miss_rate'])} | {m['pim_pb_hits']:,} | "
                     f"{m['pim_service_cycles_avg']:.2f} | {m['pim_critical_all_translation_avg']:.2f}/{m['pim_critical_all_translation_p95']} | "
                     f"{m['pim_slowest_tail_avg']:.2f}/{m['pim_slowest_tail_p95']} | "
                     f"{m['pim_isa_address_to_complete_avg']:.2f}/{m['pim_isa_address_to_complete_p95']} |")
    lines += ["", "## 有用、及时和当前指令页面", "",
              "有用率=(timely+late)/issued，及时率=timely/(timely+late)，及时且有用比例=timely/issued。",
              "这些是翻译预取使用率，并非未来某次 matrix 完整基地址的预测准确率。", "",
              "| case | PIM-trigger issued | 有用率 | 及时率 | 及时且有用 | 当前指令页 issued | 该类有用率/及时率 | 同条 PIM 首次使用 timely/late |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for c in result["cases"]:
        p, m = c["summary"]["prefetch"], c["metrics"]
        q, known = m["pim_quality"], m["quality_by_target_footprint"]["pim_known_instruction_page"]
        own = p["useful_by_consumer"]["same_pim_instruction"]
        lines.append(f"| {c['name']} | {q['issued']:,} | {_percent(q['useful_accuracy'])} | {_percent(q['timeliness'])} | "
                     f"{_percent(q['strict_accuracy'])} | {known['issued']:,} | "
                     f"{_percent(known['useful_accuracy'])}/{_percent(known['timeliness'])} | {own['timely']:,}/{own['late']:,} |")
    lines += ["", "`pim_known_instruction_page` 表示生成预取时，目标页属于触发 PIM 指令的地址集合；",
              "它不证明预取由同一条 PIM 使用。`useful_by_consumer.same_pim_instruction` 才跟踪实际首次使用者。",
              "多个等待需求合并时，同条 PIM、其他 PIM、CPU 类别可以重叠，不能相加作为互斥总数。",
              "consumer 计数限于 ticket 首次被需求使用的完成组，不包含以后所有缓存重用。footprint 分类统计已发出 ticket，",
              "不覆盖所有原始候选；known_demand_duplicate 累加真实候选和 SBFP 邻居的重复拒绝事件（含 CPU/PIM），",
              "不包含 ATP Fake PQ 拒绝，不是唯一页数或所有训练入口的拒绝总数；off 下仍可能保留 CPU 拒绝。",
              "取消过滤也改变 Fake PQ/sampler 学习，因此成对差异包含学习反馈，不只是新增当前页请求的直接收益。", "",
              "timely 的操作定义是需求在 PB 查找完成时有效命中，不保证翻译在需求最初提交前已经准备好；lead 包含 PB 查找延迟。",
              "late 表示需求合并到 prefetch-led walk；late remaining 从合并时刻起计，不包含合并前等待。",
              "SBFP 只填充 PB，不能救回已经确定 PB miss 或已开始 walk 的需求；它自身不发 walk，late 结构上为零，",
              "因此 SBFP 的 100% 条件及时率不能解释成全部需求都提前准备完毕。", "",
              "## 页表与共享资源开销", "",
              "| case | demand/prefetch walks | PTE 请求 | DRAM 读 Δ | PTW admission avg/p95 | PTWQ avg/p95 | walker service avg/p95 | PTE latency avg/p95 | walker 饱和 cycles | queue drop |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for c in result["cases"]:
        m = c["metrics"]
        lines.append(f"| {c['name']} | {m['demand_walks']:,}/{m['prefetch_walks']:,} | {c['summary']['memory_hierarchy']['pte_issued']:,} | "
                     f"{m['dram_read_delta']:+,} | {m['ptw_admission_wait_avg']:.2f}/{m['ptw_admission_wait_p95']} | "
                     f"{m['ptw_queue_wait_avg']:.2f}/{m['ptw_queue_wait_p95']} | {m['walk_service_avg']:.2f}/{m['walk_service_p95']} | "
                     f"{m['pte_latency_avg']:.2f}/{m['pte_latency_p95']} | {m['walker_saturated_cycles']:,} | {m['queue_dropped']:,} |")
    lines += ["", "共享资源为 CPU/PIM 合计。results.json 另外保留 CPU 数据 L1D/L2/LLC miss 变化、MSHR/PTWQ full、",
              "walker blocked、队列深度、预取等待/提前量、ATP enable/select/FPQ 状态和 SBFP FDT/sampler 状态。",
              "平均剩余 walk/PTE 延迟上升可能来自便宜样本被消除，需要同时看总请求量和等待。", "",
              "## 初始化敏感性与解释边界", ""]
    by_name = {c["name"]: c for c in result["cases"]}
    for state in ("on", "off"):
        cold, mid = (by_name[f"atp_sbfp_{init}_filter_{state}"]["metrics"] for init in ("cold", "mid"))
        lines.append(f"- filter {state}：cold/mid cycles={cold['cycles']:,}/{mid['cycles']:,}；"
                     f"PIM 全部翻译 avg={cold['pim_critical_all_translation_avg']:.2f}/{mid['pim_critical_all_translation_avg']:.2f}。")
    lines += ["", "cold 为 ATP counter 0/0/0，mid 为 128/32/2；两者都保留，避免只展示有利初值。",
              "所有 filter-on case 和无预取基线必须复现 Stage 5.5 cycles。source 分类旧统计累加错误已修正，",
              "它不改变时序；旧报告按 source 的计数不能直接作为新分类计数的基准。",
              "当前指标不能证明严格的全程序关键路径因果贡献；PIM 平均翻译变快也不保证整程序同比加速。",
              "本实验固定 PACC=4 trace、PIM latency=32、II=1、engine=1；后端参数是研究假设。",
              "尚未引入 PC+operand-role 完整矩阵基地址预测，这一开关对照先隔离旧预取器的适配影响。", "",
              "## 可复现性", "",
              f"trace SHA256：`{result['trace']['sha256']}`；每 case {EXPECTED_EVENTS:,} events、{EXPECTED_PIM_EVENTS:,} PIM ISA。",
              f"源码 SHA256：`{result['source']['source_sha256']}`；release binary SHA256：`{result['provenance']['binary_sha256']}`。",
              "Release、ASan/UBSan、独立 MMU 和 Python regression 均通过；结果验证事件/响应/PTE/预取分类守恒和成对配置一致。",
              "续跑只复用 fingerprint 与 audit SHA 完全一致的已验证 case；fingerprint 包含源码、配置、trace、ChampSim 和二进制。",
              "复现：`STAGE57_WORKERS=6 bash scripts/run_stage57_pim_sibling_filter.sh <ChampSim> <vcpkg-prefix> <mixed.jsonl>`。",
              "续跑增加 `STAGE57_RESUME=1`。完整结果：`reports/stage5-pim-sibling-filter/results.json`。", ""]
    return "\n".join(lines)


def stage57(output: str | Path, artifact_dir: str | Path, champsim_root: str | Path,
            champsim_deps: str | Path, mixed_trace: str | Path,
            profile_path: str | Path | None = None, workers: int = 1,
            resume: bool = False) -> dict:
    root = Path(__file__).resolve().parents[1]
    out, artifacts, champ, deps, trace = [Path(path).resolve() for path in
                                         (output, artifact_dir, champsim_root, champsim_deps, mixed_trace)]
    if out in {(root / "reports" / name).resolve() for name in ("stage5-atp-sbfp", "stage5-pim-base-prefetch")}:
        raise ValueError("Stage 5.7 must not overwrite historical Stage 5.5/5.6 results")
    out.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    temp_dir = artifacts / "tmp"
    temp_dir.mkdir(exist_ok=True)
    previous = None
    if resume and (out / "results.json").is_file():
        try:
            previous = json.loads((out / "results.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    result = {"stage": "5.7", "status": "running", "created_utc": datetime.now(timezone.utc).isoformat(),
              "source": source_identity(root), "environment": {"host": platform.node(),
              "platform": platform.platform(), "python": sys.version},
              "scope": "paired current-PIM-footprint filter ablation; PIM translation latency, timeliness and resource cost",
              "formal_baseline": "none", "excluded_policies": ["adjacent_pte", "adjacent_pte_eager"],
              "commands": [], "cases": []}
    lock = threading.Lock()

    def save() -> None:
        temporary = out / "results.json.tmp"
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(out / "results.json")

    def run(command, name, cwd=root, timeout=3600):
        env = os.environ.copy()
        env["TMPDIR"] = str(temp_dir)
        completed = subprocess.run([str(item) for item in command], cwd=cwd, env=env,
                                   capture_output=True, text=True, timeout=timeout)
        (out / f"{name}.log").write_text("$ " + " ".join(map(str, command)) + "\n" + completed.stdout +
                                         "\nSTDERR:\n" + completed.stderr, encoding="utf-8")
        with lock:
            result["commands"].append({"name": name, "command": list(map(str, command)),
                                       "exit_code": completed.returncode})
        if completed.returncode:
            raise RuntimeError(f"Stage 5.7 command failed: {name}; inspect {out / (name + '.log')}")
        return completed

    try:
        if platform.system() != "Linux":
            raise RuntimeError("Stage 5.7 acceptance must run on the Linux PIM server")
        if workers < 1:
            raise ValueError("workers must be positive")
        profile_file = Path(profile_path or root / "configs/stage5_pim_sibling_filter.json")
        profile = json.loads(profile_file.read_text(encoding="utf-8"))
        if profile["pim"]["perfect_l1"] or profile["pim"]["ideal_translation"]:
            raise ValueError("Stage 5.7 requires demand translation")
        if not profile["memory_hierarchy"]["enabled"] or not profile["memory_hierarchy"].get("pte_shared", True):
            raise ValueError("Stage 5.7 requires the shared PTE/CPU-data hierarchy")
        result["base_profile"] = profile
        if not trace.is_file():
            raise FileNotFoundError(trace)
        with trace.open("r", encoding="utf-8") as stream:
            header, mapping = json.loads(stream.readline()), json.loads(stream.readline())
        if header.get("schema") != "pim-mixed-trace-v9" or mapping.get("event") != "VM_MAP":
            raise ValueError("Stage 5.7 requires a v9 mixed trace with immediate VM_MAP")
        result["trace"] = {"path": str(trace), "bytes": trace.stat().st_size, "sha256": _sha256(trace),
                           "header": header, "mapped_segments": len(mapping.get("segments", []))}
        if result["trace"]["sha256"] != EXPECTED_TRACE_SHA256 or result["trace"]["bytes"] != EXPECTED_TRACE_BYTES:
            raise ValueError("trace differs from the accepted full SmolLM2 Stage 5 trace")
        result["champsim"] = {"path": str(champ), "base_commit": CHAMPSIM_STAGE2,
                              "head": run(["git", "rev-parse", "HEAD"], "champsim_head", champ).stdout.strip()}
        run(["git", "merge-base", "--is-ancestor", CHAMPSIM_STAGE2, "HEAD"], "champsim_base", champ)
        actual_patch = run(["git", "diff", CHAMPSIM_STAGE2, "--", "inc", "src"], "core_patch", champ).stdout
        if actual_patch.strip() != (root / "native/champsim_stage3/core.patch").read_text(encoding="utf-8").strip():
            raise ValueError("actual ChampSim core differs from the recorded core.patch")
        module_hashes = {}
        for source_dir, destination_dir in ((root / "native/mmu", champ / "pim_mmu"),
                                            (root / "native/champsim_stage3", champ / "pim_stage3")):
            destination_dir.mkdir(exist_ok=True)
            for source in source_dir.iterdir():
                if source.is_file():
                    shutil.copy2(source, destination_dir / source.name)
                    module_hashes[str((destination_dir / source.name).relative_to(champ))] = hashlib.sha256(
                        source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        result["champsim"]["module_hashes"] = module_hashes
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
            if "FAIL\t" in tests or not any(name.startswith("stage57_") for name in passed):
                raise ValueError(f"Stage 5.7 native {mode} filter tests incomplete or failed")
            result[f"native_tests_{mode}"] = passed
            run(["ctest", "--test-dir", build, "--output-on-failure"], f"ctest_{mode}")
        mmu_build = artifacts / "mmu-regression"
        run(["cmake", "-S", root / "native/mmu", "-B", mmu_build, "-DCMAKE_BUILD_TYPE=Debug"], "mmu_configure")
        run(["cmake", "--build", mmu_build, "-j", "4"], "mmu_build")
        run(["ctest", "--test-dir", mmu_build, "--output-on-failure"], "mmu_regression")
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], "python_regression")
        mmu_values = native_config(json.loads((root / "configs/xeon6_mmu_baseline.json").read_text(encoding="utf-8")))
        binary = artifacts / "build-release/pim_ooo"
        result["provenance"] = {"source_sha256": result["source"]["source_sha256"],
                                "trace_sha256": result["trace"]["sha256"],
                                "champsim_head": result["champsim"]["head"],
                                "core_patch_sha256": _sha256(root / "native/champsim_stage3/core.patch"),
                                "module_hashes": module_hashes, "binary_sha256": _sha256(binary),
                                "base_profile_sha256": _json_hash(profile), "mmu_config_sha256": _json_hash(mmu_values)}
        profiles = []
        for name, overrides in CASE_DEFINITIONS:
            case_profile = deepcopy(profile)
            case_profile["translation_prefetch"].update(overrides)
            profiles.append({"name": name, "profile": case_profile, "mmu_config": mmu_values})
        _validate_pairs(profiles)
        ordered_names = [name for name, _ in CASE_DEFINITIONS]

        def execute(template):
            case = deepcopy(template)
            name = case["name"]
            profile_path, mmu_path, audit_path = (artifacts / f"{name}.{suffix}" for suffix in
                                                  ("profile.json", "mmu.config", "audit.json"))
            profile_text = json.dumps(case["profile"], indent=2) + "\n"
            mmu_text = "".join(f"{key} {value}\n" for key, value in sorted(mmu_values.items()))
            fingerprint = _case_fingerprint(result["provenance"], case["profile"], mmu_values)
            prior = next((item for item in (previous or {}).get("cases", []) if item.get("name") == name), None)
            reuse = resume and _can_reuse(prior, fingerprint, audit_path, profile_path, mmu_path,
                                         profile_text, mmu_text)
            profile_path.write_text(profile_text, encoding="utf-8")
            mmu_path.write_text(mmu_text, encoding="utf-8")
            if reuse:
                with lock:
                    result["commands"].append({"name": f"reuse_{name}", "command": [str(audit_path)],
                                               "exit_code": 0, "reused": True})
            else:
                run([binary, profile_path, mmu_path, trace, audit_path], f"run_{name}", timeout=10800)
            audit = json.loads(audit_path.read_text(encoding="utf-8"))
            summary = deepcopy(audit["summary"])
            _normalize_post_stlb_pb(summary)
            case.update({"profile_path": str(profile_path), "mmu_config_path": str(mmu_path),
                         "audit_path": str(audit_path), "audit_sha256": _sha256(audit_path),
                         "profile_sha256": _json_hash(case["profile"]), "mmu_config_sha256": _json_hash(mmu_values),
                         "fingerprint": fingerprint, "reused": reuse, "summary": summary})
            case["validation"] = _validate_case(case)
            case["validation"]["prefetch"] = _validate_prefetch(case)
            if summary["translation_bottleneck"]["pim_isa"]["completed"] != EXPECTED_PIM_EVENTS:
                raise ValueError(f"{name}: PIM ISA lifecycle count changed")
            historical = name.removesuffix("_filter_on")
            if historical in HISTORICAL_CYCLES:
                expected_cycles = HISTORICAL_CYCLES[historical]
                if summary["cycles"] != expected_cycles:
                    raise ValueError(f"{name}: historical on/baseline timing changed: {summary['cycles']} != {expected_cycles}")
                case["validation"]["stage55_cycles_reproduced"] = expected_cycles
            with lock:
                result["cases"].append(case)
                result["cases"].sort(key=lambda item: ordered_names.index(item["name"]))
                save()
            print(f"PASS {name}: {summary['cycles']} cycles", flush=True)
            return case

        by_name = {case["name"]: case for case in profiles}
        with ThreadPoolExecutor(max_workers=min(workers, len(CASE_DEFINITIONS))) as pool:
            futures = [pool.submit(execute, by_name[name]) for name in EXECUTION_ORDER]
            for future in as_completed(futures):
                future.result()
        _validate_pairs(result["cases"])
        baseline = result["cases"][0]
        if baseline["summary"]["prefetch"]["issued"] or baseline["summary"]["mmu"]["pb_hits"]:
            raise ValueError("No-prefetch baseline contains prefetch activity")
        for case in result["cases"]:
            case["metrics"] = _pim_metrics(baseline, case)
            case["metrics"]["quality_by_target_footprint"] = {
                group: _quality(outcomes) for group, outcomes in
                case["summary"]["prefetch"]["outcomes_by_target_footprint"].items()}
            case["metrics"]["useful_by_consumer"] = case["summary"]["prefetch"]["useful_by_consumer"]
        by_name = {case["name"]: case for case in result["cases"]}
        result["pairs"] = {name: _paired_metrics(by_name[f"{name}_filter_on"], by_name[f"{name}_filter_off"])
                           for name in PAIRS}
        result["summary"] = {"cases": len(result["cases"]), "pairs": len(PAIRS),
                             "full_trace_events_per_case": EXPECTED_EVENTS, "pim_events_per_case": EXPECTED_PIM_EVENTS,
                             "workers": min(workers, len(CASE_DEFINITIONS)), "resume_enabled": resume,
                             "reused_cases": sum(case["reused"] for case in result["cases"]),
                             "best_case": max(result["cases"], key=lambda case: case["metrics"]["speedup"])["name"]}
        result["status"] = "passed"
        save()
        report = _report_text(result)
        (out / "REPORT.md").write_text(report, encoding="utf-8")
        (root / "reports/STAGE5_7_PIM_SIBLING_FILTER.md").write_text(report, encoding="utf-8")
    except Exception:
        result["status"] = "failed"
        result["error"] = traceback.format_exc()
        save()
        (out / "REPORT.md").write_text("# Stage 5.7 未通过\n\n```text\n" + result["error"] + "```\n", encoding="utf-8")
        raise
    return {"stage": "5.7", "status": result["status"], "report": str(out / "REPORT.md"), **result["summary"]}
