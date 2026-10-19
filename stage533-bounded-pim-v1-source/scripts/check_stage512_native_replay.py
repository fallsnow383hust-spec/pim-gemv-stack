#!/usr/bin/env python3
"""Audit the small native-PIM probe, not an LLM performance result.

Both replay files must use the SAME v12 trace, with summary_only=false. The
comparison is address-disambiguated ideal coherence versus legacy conservative
ordering, not native code versus the old synthetic compute slice.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path

NEW_ORDER = "address_disambiguated_ideal_coherence"
OLD_ORDER = "legacy_conservative"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_trace(path):
    path = Path(path)
    opener = gzip.open if path.suffix.lower() == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        records = [json.loads(line) for line in handle if line.strip()]
    require(len(records) > 2 and records[0].get("event") == "TRACE_HEADER"
            and records[0].get("schema") == "pim-mixed-trace-v12", "expected converted native v12 trace")
    require(records[1].get("event") == "VM_MAP", "native trace lacks replay VM map")
    header = records[0]
    require(header.get("pim_capture") == "native-instruction" and header.get("omitted_pim_support") == []
            and header.get("cpu_reference_instructions_suppressed") == 0, "trace is not per-instruction native capture")
    require(header.get("native_pim_validation", {}).get("status") == "passed", "native normalization audit missing")
    return header, records[1], records[2:]


def split_pages(va, size, write=False):
    while size:
        count = min(size, 4096 - va % 4096)
        yield va, count, write
        va, size = va + count, size - count


def operands(event):
    if event["event"] == "PIM_OP":
        for column in range(event["valid_outputs"]):
            yield from split_pages(event["matrix_va"] + column * event["matrix_column_stride_bytes"], 64)
        yield from split_pages(event["vector_va"], 64)
    else:
        for access in event["memory_accesses"]:
            yield from split_pages(access["va"], access["bytes"], access["write"])


def trace_audit(header, events, expected_pim, expected_invocations):
    names = header["register_full_to_dense"]
    writers = {}
    expected_producers = {}
    counts, pc_counts = Counter(), Counter()
    invocations = set()
    for seq, event in enumerate(events):
        require(event.get("event_seq") == seq and event.get("seq") == seq, "v12 event sequence mismatch")
        kind = event.get("event")
        require(kind in ("CPU_INSTR", "PIM_OP"), "v12 stream contains generated support/unknown event")
        counts[kind] += 1
        sources = event["address_source_registers"] + event["source_registers"]
        expected = [writers.get(reg, 0) for reg in sources]
        expected_producers[seq + 1] = expected
        annotated = {d["register"]: d["predecessor_event_seq"] + 1
                     for d in event["register_dependencies"]}
        require(annotated == {reg: writers[reg] for reg in sources if reg in writers},
                f"trace RAW annotations mismatch at event {seq}")
        if kind == "PIM_OP":
            require(len(event["source_registers"]) == 2 and event["source_registers"] == event["destination_registers"],
                    "PIM must read/write its ZMM pair")
            require(len(event["address_source_registers"]) == 5 and all(expected),
                    "PIM requires observed producers for five GPRs and two PACC halves")
            require(event.get("config_source") == "native_gpr_operands", "PIM lacks native GPR configuration")
            values = {"r8": event["matrix_va"], "r9": event["vector_va"],
                      "r10": event["matrix_column_stride_bytes"],
                      "rax": event["valid_m"], "rcx": event["valid_outputs"]}
            require(event["address_inputs"] == values, "PIM register snapshot disagrees with operands")
            require("result_va" not in event, "PIM unexpectedly writes result memory")
            invocations.add(event["invocation_id"])
            pc_counts[event["pc"]] += 1
        for register in event["destination_registers"]:
            writers[register] = seq + 1
    require(counts["PIM_OP"] == expected_pim, "unexpected native probe PIM instruction count")
    require(len(invocations) == expected_invocations == header["pim_invocations"], "unexpected GEMV invocation count")
    require(len(set(names.values())) == len(names), "dense register map aliases different full registers")
    audit = header["native_pim_validation"]
    require(audit["pim_address_operands_with_observed_producer"] == expected_pim * 5,
            "normalization did not verify every native GPR source")
    require(audit["pim_pacc_initialization_operands"] + audit["pim_pacc_carried_raw_operands"] == expected_pim * 2,
            "normalization did not verify every PACC source")
    require(audit["repeated_pim_pc_sites"] > 0 and audit["branch_instructions_in_gemv"] > 0,
            "probe lacks repeated static PIM PCs or actual loop branches")
    return expected_producers, dict(total_instructions=len(events), cpu_instructions=counts["CPU_INSTR"],
                                    pim_instructions=counts["PIM_OP"], gemv_invocations=len(invocations),
                                    pim_static_pc_sites=len(pc_counts), **{"normalization_audit": audit})


def overlaps(left, right, left_writes=False, right_writes=False):
    for a in left["addresses"]:
        if left_writes and not a["write"]:
            continue
        for b in right["addresses"]:
            if right_writes and not b["write"]:
                continue
            if max(a["pa"], b["pa"]) < min(a["pa"] + a["bytes"], b["pa"] + b["bytes"]):
                return True
    return False


def store_visible(record):
    # Matches Pipeline::store_visible: hierarchy completion OR instruction
    # completion; a no-hierarchy store has no data_accesses and uses completion.
    times = [record["completed"]]
    if record["data_accesses"]:
        times.append(max(a["completed"] for a in record["data_accesses"]))
    return min(times)


def replay_audit(payload, events, mapping, producers, ordering):
    summary = payload["summary"]
    require(summary.get("status") == "passed", "replay did not complete successfully")
    require(summary.get("summary_only") is False, "replay requires summary_only=false for timing validation")
    require(summary.get("memory_ordering", OLD_ORDER) == ordering, "replay ordering mode mismatch")
    rows = payload["instructions"]
    require(len(rows) == len(events) == summary["instructions"] == summary["retired"],
            "replay instruction/retirement count differs from captured trace")
    require(summary["translation_requests"] == summary["translation_responses"], "translation requests were not drained")
    require(summary["data_requests"] == summary["data_responses"], "data requests were not drained")
    by_id = {record["id"]: record for record in rows}
    require(sorted(by_id) == list(range(1, len(events) + 1)), "replay IDs are missing or duplicated")
    require(summary["prefetch"]["policy"] == "none", "small baseline audit requires prefetch disabled")
    pa_pages = {}
    for segment in mapping["segments"]:
        require(segment["page_size"] == 4096, "probe mapping must use 4KiB pages")
        for offset in range(0, segment["length"], 4096):
            pa_pages[(segment["va_base"] + offset) // 4096] = segment["pa_base"] + offset
    audit = Counter()
    pim_rows = []
    for identifier, event in enumerate(events, start=1):
        record = by_id[identifier]
        require(record["pc"] == event["pc"], "replay PC differs from native capture")
        expected_kind = (3 if event["event"] == "PIM_OP" else
                         2 if any(a["write"] for a in event["memory_accesses"]) else
                         1 if event["memory_accesses"] else 0)
        require(record["kind"] == expected_kind and record["fault"] is False, "replay kind or fault mismatch")
        for key in ("dispatched", "renamed", "issued", "completed", "retired"):
            require(type(record[key]) is int and record[key] >= 0, f"missing replay timestamp {key}")
        require(record["dispatched"] <= record["renamed"] <= record["issued"] <= record["completed"] <= record["retired"],
                "noncausal instruction lifecycle")
        expected_ranges = list(operands(event))
        actual_ranges = [(a["va"], a["bytes"], a["write"]) for a in record["addresses"]]
        require(actual_ranges == expected_ranges, "replay memory operands differ from captured byte ranges")
        for access in record["addresses"]:
            require(access["returned"] and not access["fault"], "address translation did not succeed")
            require(access["pa"] == pa_pages[access["va"] // 4096] + access["va"] % 4096,
                    "translated PA differs from explicit replay mapping")
            require(record["address_ready"] <= access["submitted"] <= access["completed"] <= record["translations_done"],
                    "translation began before address readiness or completed out of order")
        for access in record["data_accesses"]:
            require(record["translations_done"] <= access["submitted"] <= access["completed"],
                    "CPU data request preceded translation")
        if event["event"] != "PIM_OP":
            continue
        require(record["source_producers"] == producers[identifier], "native PIM renamed producer IDs differ from RAW oracle")
        require(len(record["physical_sources"]) == 7 and len(record["physical_destinations"]) == 2,
                "PIM does not retain all native GPR/PACC operands")
        require(record["issued"] >= max(record["data_ready"], record["translations_done"]),
                "PIM issued before operands or translations were ready")
        for producer in producers[identifier][:5]:
            require(by_id[producer]["completed"] <= record["address_ready"], "PIM translated before its GPR producer completed")
            audit["gpr_producer_timing_checks"] += 1
        for producer in producers[identifier][5:]:
            require(by_id[producer]["completed"] <= record["data_ready"] <= record["issued"],
                    "PIM issued before its PACC producer completed")
            audit["pacc_producer_timing_checks"] += 1
        audit["pim_translation_request_checks"] += len(record["addresses"])
        pim_rows.append(dict(id=identifier, invocation_id=event["invocation_id"], pc=event["pc"], slot=event["slot"],
                             gpr_producers=producers[identifier][:5], pacc_producers=producers[identifier][5:],
                             address_ready=record["address_ready"], translations_done=record["translations_done"],
                             data_ready=record["data_ready"], issued=record["issued"], completed=record["completed"],
                             execution_cycles=record["completed"] - record["issued"],
                             translation_to_issue_cycles=record["issued"] - record["translations_done"]))
    require(len(pim_rows) == summary["pim_issued"], "PIM issue count differs from captured instruction count")
    # Examine actual PA overlap, not similarity of virtual page numbers.
    stores = [record for record in rows if record["kind"] == 2]
    pims = [record for record in rows if record["kind"] == 3]
    examples = dict(raw=[], war=[], independent_store_bypass=[])
    for pim in pims:
        for store in stores:
            if store["id"] >= pim["id"]:
                continue
            visible = store_visible(store)
            overlap = overlaps(store, pim, left_writes=True)
            if overlap:
                audit["store_to_pim_pa_overlap_raw_checks"] += 1
                require(pim["issued"] >= visible, "PIM read overlapping CPU store before ideal visibility")
                if len(examples["raw"]) < 16:
                    examples["raw"].append(dict(store=store["id"], pim=pim["id"],
                                                 store_visible=visible, pim_issued=pim["issued"]))
            if ordering == OLD_ORDER:
                require(pim["issued"] >= store["retired"], "legacy PIM bypassed an older unretired store")
            elif pim["issued"] < visible:
                audit["invisible_older_store_address_resolution_checks"] += 1
                require(store["translations_done"] <= pim["issued"], "PIM bypassed older store with unknown physical addresses")
            if not overlap and pim["issued"] < store["retired"]:
                audit["independent_store_bypass_pairs"] += 1
                if len(examples["independent_store_bypass"]) < 16:
                    examples["independent_store_bypass"].append(dict(store=store["id"], pim=pim["id"],
                                                                       store_retired=store["retired"], pim_issued=pim["issued"]))
        for store in stores:
            if store["id"] <= pim["id"] or not overlaps(pim, store, right_writes=True):
                continue
            launch = min((a["submitted"] for a in store["data_accesses"]), default=store["issued"])
            audit["pim_to_store_pa_overlap_war_checks"] += 1
            require(launch >= pim["completed"], "CPU store overwrote an older PIM operand before completion")
            if len(examples["war"]) < 16:
                examples["war"].append(dict(pim=pim["id"], store=store["id"],
                                             pim_completed=pim["completed"], store_data_started=launch))
    return dict(passed=True, memory_ordering=ordering, cycles=summary["cycles"],
                measurement_cycles=summary.get("measurement", {}).get("cycles"),
                checks=dict(audit), examples=examples, pim_timeline=pim_rows,
                translation_requests=summary["translation_requests"], data_requests=summary["data_requests"])


def read_probe_stdout(path, expected_pim, expected_invocations):
    records = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and value.get("kind") == "native-loop-dbi-kernel-test":
            records.append(value)
    require(len(records) == 1, "probe stdout lacks one native-loop-dbi-kernel-test result")
    result = records[0]
    require(result.get("passed") is True and result.get("pim_markers") == expected_pim
            and result.get("gemv_calls") == expected_invocations, "functional probe result/count mismatch")
    for field in ("tail_m_and_k", "same_va_cpu_store_updates", "output_guards"):
        require(result.get(field) is True, f"functional probe did not validate {field}")
    require(result.get("accumulator_pairs") == [1, 2, 4, 8], "functional probe omitted accumulator-count coverage")
    return result


def output_store_audit(marker_path, events, expected_invocations, expected_store_instructions):
    """Check the recorded masked memory ranges, separately from numeric guards.

    An incorrectly recorded inactive lane need not affect the functional
    emulator, but does change simulated translations and memory traffic.
    """
    records = [json.loads(line) for line in Path(marker_path).read_text(encoding="utf-8").splitlines()
               if line.strip()]
    require(records and records[0].get("schema") == "pim-marker-sidecar-v3"
            and records[0].get("pim_capture") == "native-instruction", "output-store audit requires native v3 markers")
    active = None
    invocations = []
    total_stores = total_bytes = 0
    for marker in records[1:]:
        if marker.get("event") == "PIM_GEMV_BEGIN":
            require(active is None, "nested GEMV in output-store audit")
            require(marker.get("beta") == 0 and marker.get("result_dtype") == "fp32", "unsupported native output semantics")
            active = marker
        elif marker.get("event") == "PIM_GEMV_END":
            require(active is not None and marker["invocation_id"] == active["invocation_id"],
                    "unpaired GEMV in output-store audit")
            begin, end = active["seq"], marker["seq"]
            require(0 <= begin < end <= len(events), "GEMV output-store window outside captured trace")
            base, limit = active["result_va"], active["result_va"] + active["k"] * 4
            writes, stores = [], []
            for event in events[begin:end]:
                if event["event"] != "CPU_INSTR" or event.get("cpu_opcode") != "VMOVUPS":
                    continue
                accesses = [a for a in event["memory_accesses"] if a["write"]]
                if not accesses:
                    continue
                stores.append(event["event_seq"] + 1)
                for access in accesses:
                    lo, hi = access["va"], access["va"] + access["bytes"]
                    require(base <= lo < hi <= limit, "masked VMOVUPS trace includes inactive/out-of-output bytes")
                    require(lo % 4 == 0 and access["bytes"] % 4 == 0, "FP32 result store has a partial lane")
                    writes.append((lo, hi))
            cursor = base
            for lo, hi in sorted(writes):
                require(lo == cursor, "recorded result stores contain missing or duplicate bytes")
                cursor = hi
            require(cursor == limit, "recorded result stores do not cover the full FP32 output")
            require(len(stores) == (active["k"] + 15) // 16, "unexpected number of native masked VMOVUPS stores")
            total_stores += len(stores)
            total_bytes += limit - base
            invocations.append(dict(invocation_id=active["invocation_id"], k=active["k"],
                                    result_va=base, output_bytes=limit - base,
                                    vmovups_instructions=len(stores), store_instruction_ids=stores,
                                    exact_once_coverage=True, inactive_lane_bytes=0))
            active = None
    require(active is None and len(invocations) == expected_invocations, "incomplete GEMV output-store audit")
    require(total_stores == expected_store_instructions, "unexpected total masked VMOVUPS store count")
    return dict(passed=True, vmovups_instructions=total_stores, output_bytes=total_bytes,
                exact_once_coverage=True, inactive_lane_bytes=0, invocations=invocations)


def check_config_pair(native_path, legacy_path):
    if native_path is None and legacy_path is None:
        return dict(verified=False, reason="full runner configuration is not embedded in replay JSON; no config pair supplied")
    require(native_path is not None and legacy_path is not None, "provide both native and legacy configuration files")
    new = json.loads(Path(native_path).read_text(encoding="utf-8"))
    old = json.loads(Path(legacy_path).read_text(encoding="utf-8"))
    require(new["pim"].get("memory_ordering", OLD_ORDER) == NEW_ORDER
            and old["pim"].get("memory_ordering", OLD_ORDER) == OLD_ORDER, "provided configuration roles mismatch")
    keys = ("core", "pim", "translation_prefetch", "amx_timing", "memory_hierarchy", "simulation")
    normalized = []
    for config in (new, old):
        values = {key: deepcopy(config.get(key, {})) for key in keys}
        values["pim"].pop("memory_ordering", None)
        normalized.append(values)
    require(normalized[0] == normalized[1], "provided effective configurations differ beyond memory_ordering")
    return dict(verified=True, scope="provided effective JSON configuration fields; shared MMU/build provenance remains external",
                only_effective_difference="pim.memory_ordering",
                sha256={"native_config": sha256(native_path), "legacy_config": sha256(legacy_path)})


def analyze(trace, native_replay, legacy_replay, probe_stdout, *, markers, expected_pim=59,
            expected_invocations=6, expected_store_instructions=51, native_config=None, legacy_config=None):
    header, mapping, events = load_trace(trace)
    producers, capture = trace_audit(header, events, expected_pim, expected_invocations)
    numeric = read_probe_stdout(probe_stdout, expected_pim, expected_invocations)
    output_stores = output_store_audit(markers, events, expected_invocations, expected_store_instructions)
    new = replay_audit(json.loads(Path(native_replay).read_text(encoding="utf-8")), events, mapping, producers, NEW_ORDER)
    old = replay_audit(json.loads(Path(legacy_replay).read_text(encoding="utf-8")), events, mapping, producers, OLD_ORDER)
    config = check_config_pair(native_config, legacy_config)
    return dict(schema="stage512-native-replay-validation-v1", passed=True,
                scope="small compiled native GEMV probe; not a new LLM baseline or hardware calibration",
                capture=capture, functional_validation=numeric, masked_output_store_validation=output_stores,
                native_ordering=new, legacy_ordering=old,
                configuration_comparison=config,
                comparison=dict(reference="same native v12 stream with legacy memory ordering",
                                new_cycles=new["cycles"], legacy_cycles=old["cycles"],
                                cycle_reduction=old["cycles"] - new["cycles"],
                                cycle_reduction_fraction=(old["cycles"] - new["cycles"]) / old["cycles"],
                                speedup=old["cycles"] / new["cycles"]),
                boundaries=["Ideal CPU/PIM coherence is a timing assumption, not a cache coherence protocol.",
                            "Captured branches are present; the configured branch predictor and instruction fetch model are separate assumptions.",
                            "PIM execution latency remains the configured model, not a measured hardware latency.",
                            "No guaranteed speedup is required for correctness; overlapping ordering restrictions may still hide benefits."],
                sha256={name: sha256(path) for name, path in
                        (("trace", trace), ("native_replay", native_replay), ("legacy_replay", legacy_replay),
                         ("probe_stdout", probe_stdout), ("markers", markers))})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", required=True, type=Path)
    parser.add_argument("--native-replay", required=True, type=Path)
    parser.add_argument("--legacy-replay", required=True, type=Path)
    parser.add_argument("--probe-stdout", required=True, type=Path)
    parser.add_argument("--markers", required=True, type=Path)
    parser.add_argument("--native-config", type=Path)
    parser.add_argument("--legacy-config", type=Path)
    parser.add_argument("--expected-pim", type=int, default=59)
    parser.add_argument("--expected-invocations", type=int, default=6)
    parser.add_argument("--expected-store-instructions", type=int, default=51)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    require(args.expected_pim > 0 and args.expected_invocations > 0 and args.expected_store_instructions > 0,
            "expected counts must be positive")
    sources = (args.trace, args.native_replay, args.legacy_replay, args.probe_stdout, args.markers,
               args.native_config, args.legacy_config)
    require(all(args.output.resolve() != path.resolve() for path in sources if path is not None),
            "output must not overwrite input evidence")
    try:
        result = analyze(args.trace, args.native_replay, args.legacy_replay, args.probe_stdout,
                         markers=args.markers, expected_store_instructions=args.expected_store_instructions,
                         expected_pim=args.expected_pim, expected_invocations=args.expected_invocations,
                         native_config=args.native_config, legacy_config=args.legacy_config)
    except (ValueError, KeyError, TypeError) as error:
        result = dict(schema="stage512-native-replay-validation-v1", passed=False, error=str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, allow_nan=False)
        handle.write("\n")
    print(json.dumps({"passed": result["passed"], "output": str(args.output),
                      "comparison": result.get("comparison"), "error": result.get("error")}, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
