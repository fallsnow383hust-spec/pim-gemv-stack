#!/usr/bin/env python3
"""Stage 5.11: reuse one trace; validate, compare, and report in a NEW directory.

No collection/conversion, no workload edits, no deletion of prior artifacts.
Two workers are safe only with Stage 5.11's exact hierarchy-latency histogram.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

TRACE_SHA256 = "878165e7cd61afedadb6bdd66cf6a87f9fb5607605b8300857ce91095d54ad76"
BASELINE_SHA256 = "66880da30ac8f2ea7143403767d8ff6a062bdc2e5e2a026dc974984e9e9263b1"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, data):
    path = Path(path)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def timestamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def cases(base):
    result = {}
    def add(name, policy="none", suppress=True, **pim):
        cfg = copy.deepcopy(base)
        cfg["schema"] = "pim-stage511-translation-comparison-v1"
        cfg["scope"] = name
        cfg["pim"].update(pim)
        cfg["translation_prefetch"].update(policy=policy, suppress_known_pim_pages=suppress)
        result[name] = cfg
    # Schedule one upper-bound case and one principal prefetch case first.
    add("perfect_l1", perfect_l1=True)
    add("atp_sbfp_filter_off", "atp_sbfp", False)
    add("pc_stride_d4_filter_off", "pc_stride", False)
    add("atp_sbfp_filter_on", "atp_sbfp")
    add("pc_stride_d4_filter_on", "pc_stride")
    add("ideal_translation", ideal_translation=True)
    # Separate semantic predictor: only matrix-base VPN, no tile expansion.
    add("matrix_base_d4_filter_off", "pim_matrix_base_stride", False)
    add("matrix_base_d4_filter_on", "pim_matrix_base_stride")
    return result


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(summary, baseline, cfg):
    """Accounting gates valid for both real-MMU policies and oracle controls."""
    require(summary["status"] == "passed", "replay did not finish")
    require(summary["instructions"] == summary["retired"] == baseline["instructions"], "trace/retirement mismatch")
    require(summary["decode_windows"] == baseline["decode_windows"], "decode windows changed")
    require(summary["translation_requests"] == summary["translation_responses"], "whole translation loss")
    require(summary["data_requests"] == summary["data_responses"], "whole data loss")
    require(summary["ideal_translation_oracle"] == cfg["pim"]["ideal_translation"], "wrong oracle flag")
    require(summary["perfect_l1_counterfactual"] == cfg["pim"]["perfect_l1"], "wrong perfect-L1 flag")
    require(summary.get("pim_perfect_l1_counterfactual", False) == cfg["pim"].get("pim_perfect_l1", False),
            "wrong PIM-only perfect-L1 flag")
    require(summary["prefetch"]["policy"] == cfg["translation_prefetch"]["policy"], "wrong policy")
    require(summary["prefetch"].get("scope", "all") == cfg["translation_prefetch"].get("scope", "all"),
            "wrong prefetch scope")
    require(summary["prefetch"]["suppress_known_pim_pages"] == cfg["translation_prefetch"]["suppress_known_pim_pages"], "wrong filter")
    m, b = summary["measurement"], baseline["measurement"]
    for name in ("instructions", "retired", "warmup_instructions", "cpu_instructions", "pim_instructions", "translation_requests", "data_requests"):
        require(m[name] == b[name], f"measured {name} changed")
    require(m["cycles"] + m["warmup_cycles"] == summary["cycles"], "warm/measured cycle mismatch")
    require(sum(m["cycle_partition"].values()) == m["cycles"], "head-cycle partition mismatch")
    require(m["translation_requests"] == m["translation_responses"], "measured translation loss")
    require(m["data_requests"] == m["data_responses"], "measured data loss")
    require(m["pim_isa"]["completed"] == m["pim_critical_subaddress"]["instructions"] == m["pim_instructions"], "PIM completion mismatch")
    require(sum(m["pim_critical_subaddress"]["path_counts"].values()) == m["pim_instructions"], "critical paths mismatch")
    require(sum(m["translation"][origin]["requests"] for origin in ("cpu", "pim")) == m["translation_requests"], "CPU/PIM request partition")
    for origin in ("cpu", "pim"):
        t = m["translation"][origin]
        require(t["requests"] == t["completed"] == b["translation"][origin]["requests"], "translation cohort changed")
        require(t["l1_dtlb_hits"] + t["l1_dtlb_misses"] == t["completed"], "DTLB partition")
        # The implemented PB is AFTER STLB: PB hits are a subset of STLB misses.
        # Zero-latency oracle responses do not perform or classify TLB probes.
        if not cfg["pim"]["ideal_translation"]:
            require(t["stlb_hits"] + t["stlb_misses"] == t["l1_dtlb_misses"], "STLB partition")
            require(t["prefetch_buffer_hits"] <= t["stlb_misses"], "PB is not a subset of STLB misses")
    for field in ("address_ready_to_complete_cycles", "translations_done_to_issue_cycles", "translations_done_to_complete_cycles"):
        require(m["pim_isa"][field]["count"] == m["pim_instructions"], "PIM ISA sample loss")
    for field in ("submission_wait_cycles", "service_cycles", "all_translation_cycles", "slowest_only_tail_cycles"):
        require(m["pim_critical_subaddress"][field]["count"] == m["pim_instructions"], "critical sample loss")
    psc = m["mmu"]["psc"]
    require(psc["all"]["queries"] == m["mmu"]["walks"], "PSC/walk mismatch")
    groups = [psc["all"], *psc["by_walk_origin"].values(), *psc["by_demand_consumer"].values()]
    for g in groups:
        require(g["all_misses"] + g["any_hits"] == g["queries"], "PSC hit partition")
        require(sum(g["deepest_hits"].values()) == g["any_hits"], "PSC deepest partition")
        for level in g["levels"].values():
            require(level["queries"] == g["queries"] == level["hits"] + level["misses"], "PSC level partition")
    # Origins disjoint; demand consumers can overlap and include prefetch-led walks.
    for key in ("queries", "any_hits", "all_misses", "skipped_levels"):
        require(sum(g[key] for g in psc["by_walk_origin"].values()) == psc["all"][key], "PSC origin partition")
    require(m["mmu"]["demand_walks"] + m["mmu"]["prefetch_walks"] == m["mmu"]["walks"], "walk provenance")
    f = m["prefetch"]
    require(sum(f["outcomes"].values()) == f["audited"], "prefetch outcomes partition")
    require(sum(f["issued_by_trigger"].values()) == sum(f["issued_by_target_footprint"].values()) == f["issued"], "prefetch issue partition")
    require(f["outcomes"]["timely"] + f["outcomes"]["late"] <= f["issued"], "useful exceeds issued")
    for outcome, count in f["outcomes"].items():
        require(sum(g[outcome] for g in f["outcomes_by_trigger"].values()) == count, "trigger outcome partition")
        require(sum(g[outcome] for g in f["outcomes_by_target_footprint"].values()) == count, "footprint outcome partition")
    require(f["event_counters"]["issued"] <= summary["prefetch"]["issued"], "measured issues exceed whole")
    if cfg["translation_prefetch"]["policy"] == "none":
        require(summary["prefetch"]["issued"] == 0, "no-prefetch control issued prefetches")
    if cfg["pim"]["ideal_translation"] or cfg["pim"]["perfect_l1"]:
        require(m["mmu"]["walks"] == 0, "oracle performed walks")
    if cfg["pim"].get("pim_perfect_l1", False):
        require(m["translation"]["pim"]["l1_dtlb_hits"] == m["translation"]["pim"]["completed"],
                "PIM perfect-L1 produced a miss")
        require(m["mmu"]["psc"]["by_demand_consumer"]["pim"]["queries"] == 0,
                "PIM perfect-L1 performed a walk")
    if cfg["translation_prefetch"].get("scope", "all") == "pim":
        require(f["issued_by_trigger"]["cpu"] == 0 and
                sum(summary["prefetch"]["outcomes_by_trigger"]["cpu"].values()) == 0,
                "CPU triggered PIM-only prefetch")
    return {"status": "passed", "checked": ["same_workload", "retirement", "measured_translation_and_data_conservation", "cycle_partition", "PIM_samples", "PSC_origin_partition", "prefetch_cohorts"],
            "scope": "replay accounting, not model numerical equivalence"}


def legacy_equal(old, new, path="root"):
    """New observational keys allowed; every existing field must be identical."""
    if isinstance(old, dict):
        for key, value in old.items():
            require(key in new, f"lost field {path}.{key}")
            legacy_equal(value, new[key], f"{path}.{key}")
    else:
        require(old == new, f"legacy output changed at {path}: {old!r} != {new!r}")


def probe(args):
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    trace = output / "probe.jsonl"
    header = {"event": "TRACE_HEADER", "schema": "pim-mixed-trace-v10", "measurement_begin_event_seq": 160, "decode_windows": []}
    mapping = {"event": "VM_MAP", "asid": 1, "segments": [{"page_size": 4096, "length": 4096 * 8192, "va_base": 4096, "pa_base": 0x100000000}]}
    with trace.open("x", encoding="utf-8") as stream:
        for obj in (header, mapping):
            stream.write(json.dumps(obj) + "\n")
        for seq in range(960):
            if seq % 3:
                event = {"event": "CPU_INSTR", "event_seq": seq, "pc": 0x400010, "asid": 1,
                         "cpu_opcode": "VMOVUPS", "source_registers": [], "destination_registers": [60],
                         "address_source_registers": [100], "memory_accesses": [{"va": 0x1000 + (seq % 2048) * 4096, "bytes": 64, "write": False}]}
            else:
                regs = [64 + 2 * ((seq // 3) % 4), 65 + 2 * ((seq // 3) % 4)]
                event = {"event": "PIM_OP", "event_seq": seq, "pc": 0x400020, "asid": 1, "operation": "PIM_GEMV",
                         "source_registers": regs, "destination_registers": regs, "address_source_registers": [128, 129, 130],
                         "matrix_va": 0x1000 + (seq % 4096) * 4096, "vector_va": 0x1800000,
                         "matrix_layout": "column-major", "matrix_column_stride_bytes": 4096, "valid_m": 32, "valid_outputs": 32}
            stream.write(json.dumps(event) + "\n")
    profiles = {"none": read(args.profile), **cases(read(args.profile))}
    passed = []
    baseline = None
    for name, cfg in profiles.items():
        profile = output / f"{name}.config.json"
        write(profile, cfg)
        results = []
        for generation, binary in (("old", args.old_binary), ("new", args.binary)):
            result = output / f"{name}.{generation}.json"
            with (output / f"{name}.{generation}.log").open("w") as log:
                subprocess.run([binary, str(profile), args.mmu, str(trace), str(result)], stdout=log, stderr=log, check=True)
            results.append(read(result))
        legacy_equal(*results)
        if name == "none":
            baseline = results[0]["summary"]
        validate(results[1]["summary"], baseline, cfg)
        passed.append(name)
    write(output / "validation.json", {"status": "passed", "legacy_equal_cases": passed, "compared": "all old JSON fields exactly, including timing and outcomes", "trace": "synthetic v10 mixed CPU/PIM, 4 PACC, warmup boundary"})
    print(f"Stage 5.11 golden equality and accounting: {len(passed)} cases passed", flush=True)


def metrics(summary, base_cycles):
    m = summary["measurement"]
    return {"cycles": m["cycles"], "cycles_per_token": m["cycles"] / 32,
            "speedup_vs_none": base_cycles / m["cycles"], "cycle_change_pct": 100 * (m["cycles"] / base_cycles - 1),
            "head_translation_cycles": m["cycle_partition"]["translation"],
            "head_translation_fraction": m["cycle_partition"]["translation"] / m["cycles"],
            "translation": m["translation"], "pim_isa": m["pim_isa"], "pim_critical_subaddress": m["pim_critical_subaddress"],
            "mmu": m["mmu"], "memory_hierarchy": m["memory_hierarchy"], "prefetch": m.get("prefetch"),
            "pim_tq_entry_cycles": m["pim_tq_entry_cycles"],
            "pim_matrix_base_translation": m.get("pim_matrix_base_translation")}


def effects(current, baseline):
    """Cycle saving is causal control delta; wait sums are not cycle savings."""
    return {"cycle_saving_pct": 100 * (1 - current["cycles"] / baseline["cycles"]),
            "pim_all_translation_avg_delta": current["pim_critical_subaddress"]["all_translation_cycles"]["avg"] - baseline["pim_critical_subaddress"]["all_translation_cycles"]["avg"],
            "cpu_translation_avg_delta": current["translation"]["cpu"]["service_cycles_avg"] - baseline["translation"]["cpu"]["service_cycles_avg"],
            "pte_memory_transaction_delta": current["mmu"]["memory_transactions"] - baseline["mmu"]["memory_transactions"],
            "pte_dram_request_delta": current["memory_hierarchy"]["llc"]["translation_misses"] - baseline["memory_hierarchy"]["llc"]["translation_misses"],
            "l1_mshr_full_cycle_delta": current["mmu"]["l1_mshr_full_cycles"] - baseline["mmu"]["l1_mshr_full_cycles"],
            "walker_saturated_cycle_delta": current["mmu"]["walker_saturated_cycles"] - baseline["mmu"]["walker_saturated_cycles"]}


LIMITATIONS = [
    "SmolLM2-135M，8 步预热 + 32 步测量；不声称已证明稳态或代表大模型。",
    "模型端到端数值一致性尚未通过；本报告仅研究固定候选 trace 的地址翻译行为。",
    "Column-major 32×32，4 条 PACC 链，PIM 固定执行 32 cycles；不等于已验证的硬件执行时延。",
    "GEMM/AMX 在 prefill，当前 decode ROI 实际没有 AMX 指令；F16 attention 仍为 CPU fallback。",
    "4 KB synthetic VA→PA 映射；未复现服务器真实物理放置、THP 或 NUMA。",
    "perfect_l1 / ideal_translation 同时作用 CPU 与 PIM，仍保留共享每周期 4 个地址提交限制；不是 PIM 单独收益。ideal_translation 不执行 TLB probe，旧导出中由 completed-hits 算出的 miss 不应解释为真实 miss。",
    "PC-stride 训练同 PC 的已接收子地址序列；matrix_base_stride 仅训练矩阵基地址所在 VPN，尚非字节级基地址或 tile 展开预取。",
    "ATP+SBFP 是仓库中的多地址 PIM 适配实现，不将其声称为论文结果的严格复现；初始选择计数器为 0，沿 8 步预热训练。",
    "预取 outcome 是最终 ticket cohort；事件计数含末尾排空，程序测量 cycles 不含该排空。resident 项为窗口末尾未观测到使用，不直接判作错误。",
]


def summarize(output):
    output = Path(output)
    manifest = read(output / "manifest.json")
    baseline = read(manifest["baseline"])["summary"]
    base_cycles = baseline["measurement"]["cycles"]
    results = {"schema": "pim-stage511-analysis-v1", "updated_at": timestamp(), "status": "running_or_pending",
               "input": manifest, "measurement_tokens": 32, "limitations": LIMITATIONS,
               "cases": {"none": {"status": "reused_validated_baseline", "metrics": metrics(baseline, base_cycles)}}}
    for name in manifest["cases"]:
        directory = output / name
        state = read(directory / "state.json") if (directory / "state.json").exists() else {"status": "pending"}
        entry = dict(state)
        if state["status"] == "passed":
            entry["metrics"] = metrics(read(directory / "replay.json")["summary"], base_cycles)
        results["cases"][name] = entry
    statuses = [results["cases"][name]["status"] for name in manifest["cases"]]
    if all(s == "passed" for s in statuses):
        results["status"] = "complete"
    elif "failed" in statuses:
        results["status"] = "partial_failure"
    base_metrics = results["cases"]["none"]["metrics"]
    for name, entry in results["cases"].items():
        if name != "none" and "metrics" in entry:
            entry["effects_vs_none"] = effects(entry["metrics"], base_metrics)
    results["filter_off_vs_on"] = {}
    for prefix in ("atp_sbfp", "pc_stride_d4", "matrix_base_d4"):
        on = results["cases"].get(prefix + "_filter_on", {}).get("metrics")
        off = results["cases"].get(prefix + "_filter_off", {}).get("metrics")
        if on and off:
            results["filter_off_vs_on"][prefix] = effects(off, on)
    write(output / "results.json", results)
    m = baseline["measurement"]
    lines = ["# Stage 5.11：连续 decode 地址翻译与预取对照", "", f"更新时间：{results['updated_at']}；状态：`{results['status']}`。", "",
             "## 已核验的无预取 baseline", "",
             f"测量 {m['instructions']:,} 条指令，其中 {m['pim_instructions']:,} 条 PIM；共 {base_cycles:,} cycles。",
             "DTLB miss 与 STLB miss 是请求计数，实际 walk 会合并多个请求，不能混用分母。", "",
             "| 测量项 | CPU | PIM |", "|---|---:|---:|"]
    for label, key, percent in (("翻译请求", "requests", False), ("DTLB miss", "l1_dtlb_misses", False),
                                 ("DTLB miss 率", "l1_dtlb_miss_rate", True), ("STLB miss", "stlb_misses", False),
                                 ("STLB 条件 miss 率", "stlb_miss_rate", True)):
        values = [m["translation"][origin][key] for origin in ("cpu", "pim")]
        cells = [f"{v:.2%}" if percent else f"{v:,}" for v in values]
        lines.append(f"| {label} | {' | '.join(cells)} |")
    c = m["pim_critical_subaddress"]
    lines += ["", "## 瓶颈归因：先区分局部等待与整个程序", "",
              f"PIM 每条指令从地址就绪到全部翻译完成平均 **{c['all_translation_cycles']['avg']:.2f} cycles**，P95 为 {c['all_translation_cycles']['p95']}。",
              f"其中关键子地址提交前等待 {c['submission_wait_cycles']['avg']:.2f}，提交后服务 {c['service_cycles']['avg']:.2f} cycles；后者包括上游资源等待，不只是 walker 执行。",
              f"最慢子地址比第二慢地址额外晚 {c['slowest_only_tail_cycles']['avg']:.2f} cycles（P95={c['slowest_only_tail_cycles']['p95']}）；不能把它等同全部翻译开销。", "",
              f"测量段 PTW admission/queue 平均等待均为 {m['mmu']['ptw_queue_wait_cycles']['avg']:.2f} cycles；L1 MSHR full={m['mmu']['l1_mshr_full_cycles']:,}，walker saturated={m['mmu']['walker_saturated_cycles']:,} cycles。",
              "队列等待为零不代表翻译没有阻塞：请求可能被更上游的 L1 miss 资源限制。walker 饱和计数是资源状态，不能直接加到总运行时间。", "",
              f"PTE 实际访问共享 cache/DRAM {m['memory_hierarchy']['pte_latency_cycles']['count']:,} 次，平均 {m['memory_hierarchy']['pte_latency_cycles']['avg']:.2f} cycles；LLC PTE miss={m['memory_hierarchy']['llc']['translation_misses']:,}。",
              "这里的 PTE cache 是数据缓存中的页表行；PSC 缓存上层页表路径，两者不是同一个命中率。", "",
              f"按互斥 ROB-head 分类，translation 占 {m['cycle_partition']['translation']/base_cycles:.2%}，data_memory 占 {m['cycle_partition']['data_memory']/base_cycles:.2%}。这只是阻塞位置观察，不是因果加速比。理想翻译对照完成后才能报告消除 miss 的运行时间收益。", "",
              "## PSC 查询（实际 walker 启动为分母）", "", "| 来源 | 查询 | PML4 命中 | PDP 命中 | PD 命中 | 全未命中 |", "|---|---:|---:|---:|---:|---:|"]
    psc = m["mmu"]["psc"]
    for name, g in (("全部", psc["all"]), ("CPU", psc["by_walk_origin"]["cpu"]), ("PIM", psc["by_walk_origin"]["pim"])):
        values = [g["queries"], *[g["levels"][level]["hits"] for level in ("pml4", "pdp", "pd")], g["all_misses"]]
        lines.append(f"| {name} | " + " | ".join(f"{v:,}" for v in values) + " |")
    lines += ["", "同一次 walk 可在多个 PSC 层命中，因此各层命中不能相加当作查询次数。", "",
              "## 同一完整 trace 的对照", "", "| 配置 | 状态 | 测量 cycles | 相对 baseline 加速比 | PIM 全部翻译均值 |", "|---|---|---:|---:|---:|"]
    for name, entry in results["cases"].items():
        v = entry.get("metrics")
        lines.append(f"| {name} | {entry['status']} | " + (f"{v['cycles']:,} | {v['speedup_vs_none']:.5f}× | {v['pim_critical_subaddress']['all_translation_cycles']['avg']:.2f}" if v else "— | — | —") + " |")
    lines += ["", "perfect_l1：所有翻译按 1-cycle 命中；ideal_translation：0-cycle 翻译服务；均保留地址提交宽度。", "",
              "## 预取准确性、及时性与副作用", "",
              "只统计测量段指令触发的 ticket；预热触发但测量段使用的项单列，不混入准确率分母。", "",
              "| 配置 | issued | 有用/issued | 及时/有用 | PIM 触发有用/issued | 候选丢弃 | PIM 当前指令及时/迟到 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for name, entry in results["cases"].items():
        f = entry.get("metrics", {}).get("prefetch")
        if not f or f["policy"] == "none":
            continue
        pct = lambda value: "—" if value is None else f"{value:.2%}"
        use = f["useful_by_consumer"]["same_pim_instruction"]
        pim = f["outcomes_by_trigger"]["pim"]
        pim_issued = f["issued_by_trigger"]["pim"]
        pim_accuracy = (pim["timely"] + pim["late"]) / pim_issued if pim_issued else None
        lines.append(f"| {name} | {f['issued']:,} | {pct(f['useful_translation_accuracy'])} | {pct(f['timeliness_among_useful'])} | {pct(pim_accuracy)} | {f['event_counters']['queue_dropped']:,} | {use['timely']:,}/{use['late']:,} |")
    lines += ["", "有用率衡量翻译被实际 demand 使用，不等于矩阵基地址预测准确率。消费者分组可重叠；late 仍可能有益，但不能仅靠 late 次数推导节省多少程序周期。",
              "副作用须联合比较总 cycles、CPU/PIM 翻译等待、候选队列丢弃、MSHR/walker 占用和 PTE/DRAM 流量，不能只看 PTW Queue。", "",
              "## 相对无预取的收益与代价", "",
              "| 配置 | 总周期减少 | PIM 翻译均值变化 | CPU 翻译均值变化 | PTE 内存事务增量 | PTE DRAM 请求增量 |", "|---|---:|---:|---:|---:|---:|"]
    for name, entry in results["cases"].items():
        e = entry.get("effects_vs_none")
        if e:
            lines.append(f"| {name} | {e['cycle_saving_pct']:+.3f}% | {e['pim_all_translation_avg_delta']:+.2f} | {e['cpu_translation_avg_delta']:+.4f} | {e['pte_memory_transaction_delta']:+,} | {e['pte_dram_request_delta']:+,} |")
    lines += ["", "总周期减少为正表示更快；其余增量为正表示该项增加。过滤开／关的配对差异另存 results.json 的 filter_off_vs_on。", "",
              "## 范围与未解决项", "", *["- " + x for x in LIMITATIONS], "", "## 复现与工件", "",
              "使用 scripts/verify_stage511_native.sh 构建并校验；scripts/run_stage511_suite.py run 对同一压缩 trace 执行所有配置。",
              "manifest.json 固定输入与 hash；每个配置保存 config.json、replay.json、validation.json、state.json、replay.log。results.json 与本报告在每个完成点自动更新。",
              "所有实验使用新输出目录，拒绝覆盖；不重新采集、不转换、不复制大 trace。", ""]
    (output / "STAGE5_11_TRANSLATION_ANALYSIS.md").write_text("\n".join(lines), encoding="utf-8")
    return results


def run_case(name, cfg, args, baseline):
    directory = Path(args.output) / name
    directory.mkdir()
    write(directory / "config.json", cfg)
    state = {"status": "running", "started_at": timestamp()}
    write(directory / "state.json", state)
    try:
        with (directory / "replay.log").open("x") as log:
            command = [args.binary, str(directory / "config.json"), args.mmu, args.trace, str(directory / "replay.json")]
            process = subprocess.Popen(command, stdout=log, stderr=log, start_new_session=True)
            state.update(pid=process.pid, command=command)
            write(directory / "state.json", state)
            code = process.wait()
        require(code == 0, f"native replay exit {code}")
        summary = read(directory / "replay.json")["summary"]
        write(directory / "validation.json", validate(summary, baseline, cfg))
        state.update(status="passed", replay_sha256=sha256(directory / "replay.json"))
    except Exception as error:
        state.update(status="failed", error=str(error))
    state["finished_at"] = timestamp()
    write(directory / "state.json", state)
    return name, state


def run(args):
    output = Path(args.output).resolve()
    args.output = str(output)
    require(1 <= args.workers <= 2, "maximum two concurrent full replays")
    require(shutil.disk_usage(output.parent).free > 8 * 1024**3, "less than 8 GiB free; no cleanup authorized")
    output.mkdir(exist_ok=False)
    write(output / "suite-state.json", {"status": "verifying_inputs", "pid": os.getpid(), "started_at": timestamp()})
    require(sha256(args.baseline) == BASELINE_SHA256, "wrong original baseline")
    baseline = read(args.baseline)["summary"]
    require(baseline["measurement"]["instructions"] == 2288697050, "not formal 8w32m baseline")
    profiles = cases(read(args.profile))
    stat = Path(args.trace).stat()
    manifest = {"created_at": timestamp(), "trace": args.trace, "trace_sha256": TRACE_SHA256,
                "trace_hash_verified_this_run": False, "trace_bytes": stat.st_size, "trace_mtime_ns": stat.st_mtime_ns,
                "baseline": args.baseline, "baseline_sha256": BASELINE_SHA256,
                "binary": args.binary, "binary_sha256": sha256(args.binary),
                "mmu": args.mmu, "mmu_sha256": sha256(args.mmu), "profile": args.profile, "profile_sha256": sha256(args.profile),
                "script_sha256": sha256(__file__), "workers": args.workers, "cases": list(profiles)}
    write(output / "manifest.json", manifest)
    summarize(output)
    print("Verifying existing compressed trace SHA256 once; no new trace file", flush=True)
    require(sha256(args.trace) == TRACE_SHA256, "trace hash mismatch")
    manifest["trace_hash_verified_this_run"] = True
    manifest["trace_hash_verified_at"] = timestamp()
    write(output / "manifest.json", manifest)
    write(output / "suite-state.json", {"status": "running", "pid": os.getpid(), "updated_at": timestamp()})
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_case, name, cfg, args, baseline) for name, cfg in profiles.items()]
        while futures:
            done, _ = concurrent.futures.wait(futures, timeout=30, return_when=concurrent.futures.FIRST_COMPLETED)
            for future in done:
                name, state = future.result()
                print(name, json.dumps(state), flush=True)
                futures.remove(future)
            summarize(output)
    result = summarize(output)
    write(output / "suite-state.json", {"status": result["status"], "finished_at": timestamp()})
    require(result["status"] == "complete", "one or more comparison cases failed; see results.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("probe", "run"):
        p = sub.add_parser(name)
        for arg in ("binary", "profile", "mmu", "output"):
            p.add_argument("--" + arg, required=True)
        if name == "probe":
            p.add_argument("--old-binary", required=True)
        else:
            p.add_argument("--trace", required=True)
            p.add_argument("--baseline", required=True)
            p.add_argument("--workers", type=int, default=2)
    p = sub.add_parser("summarize")
    p.add_argument("--output", required=True)
    args = parser.parse_args()
    if args.action == "probe":
        probe(args)
    elif args.action == "run":
        run(args)
    else:
        summarize(args.output)


if __name__ == "__main__":
    main()
