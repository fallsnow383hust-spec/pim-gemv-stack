"""Causal translation-prefetch experiments on the shared ChampSim hierarchy."""
from __future__ import annotations

from collections import Counter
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
from .mmu_stage2 import native_config
from .model import GemvProblem, HardwareContext, PagePolicy
from .ooo_stage3 import CHAMPSIM_STAGE2, validate_audit
from .plan import compile_plan
from .runtime import PIMRuntime, allocate_runtime_buffers
from .trace import write_trace
from .validation import validate_trace

POLICIES = ("none", "next_page", "pc_stride", "adjacent_pte")
PF_DEFAULT = dict(policy="none", distance=4, queue=32, outstanding=4, issue_ports=1, history=64, adjacent_latency=2)


def check_prefetch(audit: dict, profile: dict) -> dict:
    """Recount tickets and verify current-instruction provenance independently."""
    s, events = audit["summary"], audit["prefetch_events"]
    p, f = s["prefetch"], profile["translation_prefetch"]
    def require(ok, message):
        if not ok:
            raise ValueError(message)
    counts = Counter(e["outcome"] for e in events)
    require(all(counts[k] == v for k, v in p["outcomes"].items()), "prefetch outcome counter mismatch")
    issued = [e for e in events if e["issued"] is not None]
    require(len(issued) == p["issued"] == p["walk_requests"] + p["adjacent_installs"], "issued-ticket conservation")
    require(len(events) + p["duplicate"] + p["queue_dropped"] + p["invalid"] == p["candidates"], "candidate conservation")
    require(p["peak_queue"] <= f["queue"] and p["peak_outstanding"] <= f["outstanding"], "prefetch resource overflow")
    require(p["known_demand_duplicate"] <= p["duplicate"], "known-demand duplicate accounting")
    require(s["dtlb_ingress_block_cycles"] == 0,
            "MMU transport-retention bound became an undocumented timing bottleneck")
    require(s["mmu"]["prefetch_completed"] == p["walk_requests"], "prefetch response loss")
    if not profile["pim"].get("perfect_l1"):
        require(s["mmu"]["demand_completed"] == s["translation_responses"], "demand response loss")
    instructions = {i["id"]: i for i in audit["instructions"]}
    pb_returns = {(a["page_shift"], a["va"] >> a["page_shift"], a["completed"])
                  for row in audit["instructions"] for a in row["addresses"] if a["path"] == "pb"}
    for e in events:
        require(e["outcome"] not in ("queued", "inflight"), "undrained speculation")
        ins = instructions[e["instruction"]]
        require(e["pc"] == ins["pc"] and e["generated"] >= ins["address_ready"], "unready/future instruction input")
        trigger = [a for a in ins["addresses"] if a["va"] == e["trigger_va"] and a["submitted"] <= e["generated"]]
        require(bool(trigger), "prediction has no prior accepted demand trigger")
        known_vpns = {a["va"] >> 12 for a in ins["addresses"]}
        require(e["va"] >> 12 not in known_vpns,
                "predictor claimed an already-known sibling demand from the current instruction")
        if e["issued"] is not None:
            require(e["issued"] >= e["generated"], "candidate issued before trigger")
        if e["outcome"] == "timely":
            require(e["filled"] is not None and e["first_use"] >= e["filled"], "timeliness ordering")
            require((e["page_shift"], e["va"] >> e["page_shift"], e["first_use"]) in pb_returns, "timely ticket has no demand PB response")
        if f["policy"] == "adjacent_pte":
            require(e["va"] >> (e["page_shift"] + 3) == e["trigger_va"] >> (e["page_shift"] + 3), "adjacent candidate not in returned PTE group")
            if e["filled"] is not None:
                require(e["filled"] >= e["generated"] + f["adjacent_latency"], "adjacent extraction bypassed latency")
    h, m = s["memory_hierarchy"], s["mmu"]
    require(h["pte_issued"] == h["pte_completed"] == m["memory_transactions"], "PTE shared hierarchy conservation")
    require(h["l1d"]["translation_hits"] + h["l1d"]["translation_misses"] == h["pte_issued"], "PTE bypassed shared L1D")
    require(m["walks"] == m["demand_walks"] + m["prefetch_walks"], "walk attribution")
    require(m["pte_references"] == m["demand_pte_references"] + m["prefetch_pte_references"], "PTE attribution")
    useful = counts["timely"] + counts["late"]
    return dict(status="passed", issued=p["issued"], **dict(counts),
                timely_accuracy=counts["timely"] / p["issued"] if p["issued"] else None,
                useful_accuracy=useful / p["issued"] if p["issued"] else None,
                timely_fraction_of_useful=counts["timely"] / useful if useful else None)


def stage4(output, artifact_dir, champsim_root, champsim_deps, profile_path=None) -> dict:
    root = Path(__file__).resolve().parents[1]
    out, artifacts, champ, deps = [Path(p).resolve() for p in (output, artifact_dir, champsim_root, champsim_deps)]
    out.mkdir(parents=True, exist_ok=True); artifacts.mkdir(parents=True, exist_ok=True)
    result = dict(stage=4, status="running", created_utc=datetime.now(timezone.utc).isoformat(), source=source_identity(root),
                  environment=dict(host=platform.node(), platform=platform.platform(), python=sys.version), commands=[], cases=[])

    def save():
        (out / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def run(cmd, name, cwd=root, timeout=1800):
        r = subprocess.run(list(map(str, cmd)), cwd=cwd, capture_output=True, text=True, timeout=timeout)
        (out / f"{name}.log").write_text("$ " + " ".join(map(str, cmd)) + "\n" + r.stdout + "\nSTDERR:\n" + r.stderr, encoding="utf-8")
        result["commands"].append(dict(name=name, command=list(map(str, cmd)), exit_code=r.returncode))
        if r.returncode:
            raise RuntimeError(f"Stage 4 gate failed: {name}; inspect {out / (name + '.log')}")
        return r

    try:
        if platform.system() != "Linux":
            raise RuntimeError("Stage 4 acceptance runs on the Linux server")
        base = json.loads(Path(profile_path or root / "configs/stage35_shared_hierarchy.json").read_text())
        if not base["memory_hierarchy"]["enabled"] or base["pim"]["ideal_translation"]:
            raise ValueError("expected shared hierarchy with demand translation")
        base["translation_prefetch"] = PF_DEFAULT.copy()
        base["assumptions"]["prefetch"] = "Stage 4 finite causal predictors; policies compared with identical MMU/cache/compute resources"
        result["base_profile"] = base
        result["champsim"] = dict(path=str(champ), head=run(["git", "rev-parse", "HEAD"], "champsim_head", champ).stdout.strip())
        run(["git", "merge-base", "--is-ancestor", CHAMPSIM_STAGE2, "HEAD"], "champsim_base", champ)
        patch = run(["git", "diff", CHAMPSIM_STAGE2, "--", "inc", "src"], "core_patch", champ).stdout
        if patch.strip() != (root / "native/champsim_stage3/core.patch").read_text().strip():
            raise ValueError("unreviewed ChampSim core changes")
        hashes = {}
        for src, dst in ((root / "native/mmu", champ / "pim_mmu"), (root / "native/champsim_stage3", champ / "pim_stage3")):
            for file in src.iterdir():
                if file.is_file():
                    data = file.read_bytes().replace(b"\r\n", b"\n")
                    if (dst / file.name).read_bytes().replace(b"\r\n", b"\n") != data:
                        raise ValueError(f"module copy mismatch: {file.name}")
                    hashes[str((dst / file.name).relative_to(champ))] = hashlib.sha256(data).hexdigest()
        result["champsim"]["module_hashes"] = hashes
        run(["lscpu"], "cpu"); result["environment"]["compiler"] = run(["c++", "--version"], "compiler").stdout.splitlines()[0]
        for mode in ("release", "sanitizers"):
            build = artifacts / f"build-{mode}"
            run(["cmake", "-S", root / "native/champsim_stage3", "-B", build, f"-DCHAMPSIM_ROOT={champ}", f"-DCHAMPSIM_DEPS={deps}",
                 "-DCMAKE_BUILD_TYPE=Release" if mode == "release" else "-DCMAKE_BUILD_TYPE=Debug",
                 f"-DPIM_STAGE3_SANITIZE={'ON' if mode == 'sanitizers' else 'OFF'}"], f"configure_{mode}")
            run(["cmake", "--build", build, "-j", "4"], f"build_{mode}")
            text = run([build / "pim_ooo", "--self-test"], f"native_tests_{mode}").stdout
            tests = [line.split("\t")[1] for line in text.splitlines() if line.startswith("PASS\t")]
            required = {"multi_address_group_has_no_cross_instruction_round_robin",
                        "group_owner_survives_DTLB_ingress_backpressure",
                        "known_current_instruction_VPNs_are_not_prefetch_targets",
                        "stage4_perfect_L1_keeps_one_cycle_and_submission_width"}
            if not required.issubset(tests) or "FAIL\t" in text:
                raise ValueError("missing Stage 4 pipeline tests")
            result[f"native_tests_{mode}"] = tests
            mb = artifacts / f"mmu-{mode}"
            run(["cmake", "-S", root / "native/mmu", "-B", mb, "-DCMAKE_BUILD_TYPE=Debug",
                 f"-DPIM_MMU_SANITIZE={'ON' if mode == 'sanitizers' else 'OFF'}"], f"mmu_configure_{mode}")
            run(["cmake", "--build", mb, "-j", "4"], f"mmu_build_{mode}")
            text = run([mb / "mmu_tests"], f"mmu_tests_{mode}").stdout
            result[f"mmu_tests_{mode}"] = [line.split("\t")[1] for line in text.splitlines() if line.startswith("PASS\t")]
            if "stage4_known_sibling_VPN_is_not_a_prefetch" not in result[f"mmu_tests_{mode}"] or "FAIL\t" in text:
                raise ValueError("missing Stage 4 MMU tests")
        run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], "python_regression")
        mmu_values = native_config(json.loads((root / "configs/xeon6_mmu_baseline.json").read_text()))
        traces, runs = {}, {}
        binary = artifacts / "build-release/pim_ooo"

        def trace_for(m, k, pairs, page):
            name = f"m{m}_k{k}_r{pairs}_{page}"
            if name not in traces:
                problem, hw = GemvProblem(m, k, beta=1.0), HardwareContext(pacc_registers=pairs)
                rt = PIMRuntime(compile_plan(problem, hw), allocate_runtime_buffers(problem, hw, trace_only=True), page_policy=PagePolicy(page))
                traces[name] = write_trace(rt, artifacts / f"{name}.jsonl")
                validate_trace(traces[name])
            return name, traces[name]

        def execute(m, k, pairs, page, policy="none", *, dtlb_width=4, tq=32, distance=None, pb=64, perfect=False, group="main"):
            if distance is None:
                distance = 1 if policy == "next_page" else 4
            tn, trace = trace_for(m, k, pairs, page)
            name = f"{tn}_{policy}_dtlbw{dtlb_width}_tq{tq}_d{distance}_pb{pb}" + ("_perfectL1" if perfect else "")
            if name in runs:
                return runs[name]
            profile = deepcopy(base)
            profile["pim"].update(translation_queue=tq, perfect_l1=perfect)
            profile["translation_prefetch"].update(policy=policy, distance=distance)
            # This is a transport-retention bound, not a separately evaluated
            # microarchitectural queue. It scales with the explicit PIM TQ so
            # a TQ-depth sensitivity cannot accidentally be dominated by it.
            values = {**mmu_values, "l1_ports": dtlb_width, "pb_entries": pb, "pb_ways": pb,
                      "ingress": max(mmu_values["ingress"], 34 * tq)}
            cfg, mc, ap = [artifacts / (name + suffix) for suffix in (".profile.json", ".mmu.config", ".audit.json")]
            cfg.write_text(json.dumps(profile, indent=2)); mc.write_text("".join(f"{key} {value}\n" for key, value in sorted(values.items())))
            run([binary, cfg, mc, trace, ap], "run_" + name)
            audit = json.loads(ap.read_text())
            checked, pf = validate_audit(trace, audit, profile), check_prefetch(audit, profile)
            case = dict(name=name, trace=tn, m=m, k=k, pairs=pairs, page=page, policy=policy, dtlb_width=dtlb_width, tq=tq,
                        distance=distance, pb=pb, perfect=perfect, group=group, validation=checked, prefetch_validation=pf,
                        summary=audit["summary"], audit_path=str(ap), profile_path=str(cfg), mmu_config_path=str(mc),
                        transport_retention_requests=values["ingress"],
                        trace_sha256=hashlib.sha256(trace.read_bytes()).hexdigest())
            result["cases"].append(case); runs[name] = case
            save(); print(f"PASS {name}: {case['summary']['cycles']} cycles", flush=True)
            return case

        for m, k in ((37, 65), (4096, 64), (8193, 129)):
            for page in (p.value for p in PagePolicy):
                for pairs in (1, 4):
                    for policy in POLICIES:
                        execute(m, k, pairs, page, policy)
        for m, k in ((256, 4096), (4096, 2048)):
            for policy in POLICIES:
                execute(m, k, 4, "4k", policy, group="working_set")
        for dtlb_width in (1, 2, 8, 33):
            for policy in POLICIES:
                execute(8193, 129, 4, "4k", policy, dtlb_width=dtlb_width, group="policy_port_sensitivity")
        for page in ("4k", "1g"):
            for dtlb_width in (1, 2, 4, 8, 33):
                for perfect in (False, True):
                    execute(8193, 129, 4, page, dtlb_width=dtlb_width, perfect=perfect, group="port_counterfactual")
            for tq in (16, 64):
                execute(8193, 129, 4, page, tq=tq, group="queue_sensitivity")
        for policy in ("next_page", "pc_stride"):
            for distance in (1, 2, 4, 8):
                execute(4096, 2048, 4, "4k", policy, distance=distance, group="distance")
        for pb in (32, 128):
            execute(8193, 129, 4, "4k", "adjacent_pte", pb=pb, group="PB_capacity")

        # Keep the entire previous demand-only timing/PA result as a regression oracle.
        previous = root / "artifacts/stage35-multi-address-server"
        matched = 0
        def contains_old(new, old):
            if isinstance(old, dict):
                return all(k in new and contains_old(new[k], v) for k, v in old.items())
            return new == old
        for case in result["cases"]:
            if case["group"] == "main" and case["policy"] == "none":
                old = json.loads((previous / (case["trace"] + ".audit.json")).read_text())
                new = json.loads(Path(case["audit_path"]).read_text())
                if not contains_old(new, old):
                    raise ValueError("demand-only Stage 3.5 regression: " + case["name"])
                matched += 1
        result["stage35_exact_regressions"] = matched
        for policy in POLICIES:
            case = execute(37, 65, 4, "4k", policy)
            trace = traces[case["trace"]]
            for mode in ("release", "sanitizers"):
                dest = artifacts / f"replay_{policy}_{mode}.audit.json"
                run([artifacts / f"build-{mode}/pim_ooo", case["profile_path"], case["mmu_config_path"], trace, dest], f"replay_{policy}_{mode}")
                if dest.read_bytes() != Path(case["audit_path"]).read_bytes():
                    raise ValueError("determinism/build mismatch: " + policy)

        # Every prefetch case uses a no-prefetch reference with exactly the same
        # DTLB width, queue, PB capacity and compute resources.
        for candidate in list(result["cases"]):
            if candidate["policy"] != "none":
                execute(candidate["m"], candidate["k"], candidate["pairs"], candidate["page"],
                        dtlb_width=candidate["dtlb_width"], tq=candidate["tq"], pb=candidate["pb"],
                        group="matched_no_prefetch_reference")
        baselines = {c["trace"]: c for c in result["cases"] if c["policy"] == "none" and not c["perfect"] and
                     c["dtlb_width"] == 4 and c["tq"] == 32 and c["pb"] == 64}
        matched_baselines = {(c["trace"], c["dtlb_width"], c["tq"], c["pb"]): c for c in result["cases"]
                             if c["policy"] == "none" and not c["perfect"]}
        for c in result["cases"]:
            b = baselines[c["trace"]]
            if c["policy"] != "none" or c["dtlb_width"] != 4 or c["tq"] != 32 or c["pb"] != 64:
                b = matched_baselines[(c["trace"], c["dtlb_width"], c["tq"], c["pb"])]
            bs, s = b["summary"], c["summary"]
            if c["validation"]["semantic_signature"] != b["validation"]["semantic_signature"]:
                raise ValueError("policy changed semantic address/register trace")
            c["comparison"] = dict(reference=b["name"], speedup=bs["cycles"] / s["cycles"],
                demand_walk_reduction=(bs["mmu"]["demand_walks"] - s["mmu"]["demand_walks"]) / bs["mmu"]["demand_walks"] if bs["mmu"]["demand_walks"] else None,
                total_walk_delta=s["mmu"]["walks"] - bs["mmu"]["walks"], pte_line_delta=s["memory_hierarchy"]["pte_issued"] - bs["memory_hierarchy"]["pte_issued"])
        result["status"] = "passed"
        result["summary"] = dict(cases=len(result["cases"]), traces=len(traces), policies=list(POLICIES), stage35_corrected_exact_regressions=matched,
            native_tests_per_build=len(result["native_tests_release"]), mmu_tests_per_build=len(result["mmu_tests_release"]),
            deterministic_and_sanitizer_policy_replays=len(POLICIES))
    except Exception:
        result["status"] = "failed"; result["error"] = traceback.format_exc(); save()
        (out / "REPORT.md").write_text("# Stage 4 验收未通过\n\n```text\n" + result["error"] + "```\n", encoding="utf-8")
        raise
    save(); write_report(result, out)
    return dict(stage=4, status=result["status"], report=str(out / "REPORT.md"), **result["summary"])


def write_report(result, out):
    lines = ["# Stage 4：翻译预取实现与服务器验收", "", f"状态：{result['status']}；运行节点：{result['environment']['host']}。", "",
             "## 实现与验收", "", "```json", json.dumps(result["summary"], indent=2, ensure_ascii=False), "```", "",
             "无预取、next-page、PC-stride和adjacent-PTE使用相同MMU、PB及cache/DRAM配置。",
             "next-page与PC-stride只观察已接受的demand顺序；任何落在当前多地址指令已知VPN集合内的候选都按重复请求抑制。",
             "相邻PTE策略只读取已经返回的64B物理行中的有效leaf，2-cycle后争用共享fill端口；不会将非leaf解释成大页。",
             "各策略具有32候选队列、4个在途预取上限、1候选发射/cycle、64项去重历史；PC-stride另外具有64项PC历史。PB主配置64项。MMU传输保留容量随PIM TQ深度按34×TQ扩展，不把它当作独立瓶颈。",
             "这些是可解释的机制基线，非ATP/SBFP/Pythia原论文的完整复现。旧pim_column把当前指令已知子地址误称为预测，已删除。", "",
             "## 指标口径", "",
             "timely：预取PB条目被第一个有效demand命中；late：demand合并进由预取率先发起且尚未完成的walk；redundant：预取命中已有翻译或跟随已有demand。",
             "每个预取ticket只归类一次。timely accuracy=timely/issued；useful accuracy=(timely+late)/issued。未使用条目分为evicted和ROI结束后仍resident。",
             "demand-walk reduction按无预取对照计算，可为负。它不是逐请求的因果coverage；乱序时序和合并变化会改变walk计数。",
             "性能cycles只到最后一条架构指令退休。此后取消未发射候选、排空已发射预取，单独报告prefetch_drain_cycles；流量统计含该尾部，不能把尾部周期计入应用时长。",
             "TQ按entry-cycle划分等待原因；translated_waiting_RAW表示翻译已经完成仍等待寄存器依赖。它不能归因于翻译miss。", "",
             "## 每组结果", "", "| Shape / 页 / ZMM pairs | 策略 | cycles | speedup | demand walks | 总walks | timely / late / issued | PTE lines |", "|---|---|---:|---:|---:|---:|---:|---:|"]
    for c in result["cases"]:
        if c["group"] not in ("main", "working_set"):
            continue
        s, p = c["summary"], c["summary"]["prefetch"]
        lines.append(f"| {c['m']}×{c['k']} / {c['page']} / {c['pairs']} | {c['policy']} | {s['cycles']} | {c['comparison']['speedup']:.4f} | {s['mmu']['demand_walks']} | {s['mmu']['walks']} | {p['outcomes']['timely']} / {p['outcomes']['late']} / {p['issued']} | {s['memory_hierarchy']['pte_issued']} |")
    lines += ["", "## 共享DTLB宽度与寄存器依赖对照", "", "perfect L1保留共享DTLB请求宽度并固定1-cycle响应。宽度扫描统一改变子地址提交与L1 DTLB查询带宽；不再存在两个可独立设置的入口宽度。STLB/MSHR/PTW资源均保留。", "",
              "| 页 | 共享DTLB请求/查询宽度 | TQ | perfect L1 | cycles | 已译但等RAW的TQ entry-cycles |", "|---|---:|---:|---|---:|---:|"]
    for c in result["cases"]:
        if c["m"] == 8193 and c["pairs"] == 4 and c["policy"] == "none" and c["page"] in ("4k", "1g"):
            s = c["summary"]
            lines.append(f"| {c['page']} | {c['dtlb_width']} | {c['tq']} | {c['perfect']} | {s['cycles']} | {s['tq_entry_cycles'].get('translated_waiting_RAW', 0)} |")
    lines += ["", "## 预取策略的端口敏感性", "", "此处每个speedup都以相同端口配置的无预取case为分母。", "",
              "| 共享DTLB宽度 | 策略 | cycles | speedup | timely | late | issued |", "|---|---|---:|---:|---:|---:|---:|"]
    for c in result["cases"]:
        if c["group"] == "policy_port_sensitivity":
            s, p = c["summary"], c["summary"]["prefetch"]
            lines.append(f"| {c['dtlb_width']} | {c['policy']} | {s['cycles']} | {c['comparison']['speedup']:.4f} | {p['outcomes']['timely']} | {p['outcomes']['late']} | {p['issued']} |")
    lines += ["", "## 适用范围与复现", "", "这是受控GEMV compute slice的机制实验，保持column-major、固定tile和双ZMM语义；实际LLM交织访存属于后续阶段。",
              "主套件含24条原有shape/page/blocking trace，新增宽输出和超过STLB容量的工作集。距离、PB容量和端口敏感性见results.json中的group字段。",
              "所有逐指令VA/PA/PC、依赖时间、预取触发及结果见各case的audit_path。诊断日志不是预测器可读取的状态。",
              "源码指纹、机器、命令、语义签名与独立审计记录保存在results.json。运行方式：", "",
              "```bash", "bash scripts/run_stage4.sh /home/xfy/projects/ChampSim-pim-stage3 /home/xfy/projects/ChampSim/vcpkg_installed/x64-linux", "```", ""]
    (out / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
