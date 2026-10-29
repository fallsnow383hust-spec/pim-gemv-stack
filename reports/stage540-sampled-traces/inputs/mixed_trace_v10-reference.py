"""Lossless CPU byte ranges and continuous-decode ROI normalization.

Unlike v9 this format never substitutes one byte for an unknown access width.
Full Pin register IDs are remapped injectively, not truncated to eight bits.
The original CPU JSONL and marker sidecar remain the provenance artifacts.
"""
from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from typing import Iterator

from .mixed_trace import (GemvMarker, _header, _jsonl, _memory_intervals,
                          _raw_dependency, _retarget_pim_records, _vm_map)

SCHEMA = "pim-mixed-trace-v10"
U64_MAX = (1 << 64) - 1
AMX_OPS = {"LDTILECFG", "STTILECFG", "TILERELEASE", "TILEZERO",
           "TILELOADD", "TILELOADDT1", "TILESTORED", "TDPBF16PS"}


def _reg(value: object) -> int:
    if type(value) is not int or not 0 < value <= 65535:
        raise ValueError(f"invalid full register ID: {value!r}")
    return value


def _open_cpu_text(path: str | Path, mode: str):
    """Stream plain JSONL or gzip, selected explicitly by a .gz suffix.

    Compression does not change normalized records or headers. Compressed
    container bytes may differ due to gzip timestamps; provenance hashes must
    identify the actual compressed artifact or its decompressed byte stream.
    """
    path = Path(path)
    if path.suffix.lower() == ".gz":
        return gzip.open(path, mode + "t", encoding="utf-8", newline="\n", compresslevel=1)
    return path.open(mode, encoding="utf-8", newline="\n")


def read_cpu_trace(path: str | Path) -> Iterator[dict]:
    with _open_cpu_text(path, "r") as handle:
        index = 0
        for line in handle:
            if not line.strip():
                continue
            event = json.loads(line)
            if event.get("event") != "CPU_INSTR" or event.get("cpu_instruction_index") != index:
                raise ValueError("CPU JSONL instruction order/schema mismatch")
            if type(event.get("pc")) is not int or not 0 <= event["pc"] <= U64_MAX:
                raise ValueError("invalid instruction PC")
            if not isinstance(event.get("cpu_opcode"), str) or not event["cpu_opcode"]:
                raise ValueError("CPU instruction lacks opcode")
            for field in ("source_registers", "destination_registers", "address_source_registers"):
                if not isinstance(event.get(field), list):
                    raise ValueError(f"CPU instruction lacks {field}")
                for value in event[field]:
                    _reg(value)
            if not isinstance(event.get("memory_accesses"), list):
                raise ValueError("CPU instruction lacks authoritative memory_accesses")
            for access in event["memory_accesses"]:
                va, size = access.get("va"), access.get("bytes")
                if (type(va) is not int or type(size) is not int or size <= 0
                        or size > (1 << 20) or va < 0 or va > U64_MAX - (size - 1)):
                    raise ValueError("invalid CPU memory byte range")
                if type(access.get("write")) is not bool:
                    raise ValueError("memory access requires explicit write flag")
            op = event["cpu_opcode"]
            if op.startswith(("TILE", "TDP", "LDTILE", "STTILE")) and op not in AMX_OPS:
                raise ValueError(f"unsupported AMX opcode {op}")
            if op in ("TILELOADD", "TILELOADDT1", "TILESTORED", "TDPBF16PS"):
                shape = event.get("amx", {})
                rows, cols = shape.get("rows", 0), shape.get("col_bytes", 0)
                if not (type(rows) is int and type(cols) is int and 1 <= rows <= 16
                        and 1 <= cols <= 64):
                    raise ValueError("AMX instruction lacks valid active TILECFG shape")
                if op == "TDPBF16PS":
                    pairs = shape.get("reduction_pairs", 0)
                    if type(pairs) is not int or not 1 <= pairs <= 16 or cols % 4:
                        raise ValueError("invalid AMX BF16 dot-product shape")
                    if event["memory_accesses"]:
                        raise ValueError("AMX dot product must not invent memory accesses")
                else:
                    ranges = event["memory_accesses"]
                    if cols % 4 or len(ranges) != rows or any(a["bytes"] != cols for a in ranges):
                        raise ValueError("AMX memory accesses must contain every complete tile row")
                    if any(a["write"] != (op == "TILESTORED") for a in ranges):
                        raise ValueError("AMX memory direction mismatch")
                    if rows > 2 and len({ranges[i]["va"] - ranges[i-1]["va"] for i in range(1, rows)}) != 1:
                        raise ValueError("AMX rows have inconsistent dynamic stride")
            if op == "TILEZERO":
                shape = event.get("amx", {})
                rows, cols = shape.get("rows"), shape.get("col_bytes")
                if (type(rows) is not int or type(cols) is not int or not 1 <= rows <= 16
                        or not 4 <= cols <= 64 or cols % 4 or event["memory_accesses"]):
                    raise ValueError("invalid TILEZERO active shape")
            # Compatibility address lists are derived, never consulted as truth.
            event["source_memory"] = [a["va"] for a in event["memory_accesses"] if not a["write"]]
            event["destination_memory"] = [a["va"] for a in event["memory_accesses"] if a["write"]]
            yield event
            index += 1


def read_markers(path: str | Path) -> tuple[dict, list[dict], dict]:
    records = _jsonl(path)
    if not records or records[0].get("event") != "TRACE_META":
        raise ValueError("sidecar lacks TRACE_META")
    meta = records[0]
    if (meta.get("schema") != "pim-marker-sidecar-v2"
            or meta.get("cpu_trace_format") != "cpu-jsonl-v1"
            or meta.get("trace_record_bytes") != 0
            or meta.get("strict_single_thread") is not True
            or meta.get("cores") != 1 or meta.get("threads") != 1):
        raise ValueError("expected strict 1C1T wide CPU sidecar v2")
    summary = None
    roi = False
    ended = False
    gemv = None
    decode = None
    expected_decode = 0
    measured = False
    measured_steps = 0
    position = 0
    for record in records[1:]:
        event = record.get("event")
        if event == "TRACE_SUMMARY":
            if not ended or summary is not None:
                raise ValueError("invalid TRACE_SUMMARY ordering")
            summary = record
            continue
        if summary is not None:
            raise ValueError("event after TRACE_SUMMARY")
        current = record.get("cpu_instruction_index")
        if type(current) is not int or current < position:
            raise ValueError("marker CPU positions not in program order")
        position = current
        for key in ("core_id", "thread_id"):
            if key in record and record[key] != meta[key]:
                raise ValueError("marker core/thread ownership mismatch")
        if event == "ROI_BEGIN":
            if roi or ended or current != 0:
                raise ValueError("invalid ROI_BEGIN")
            roi = True
        elif not roi or ended:
            raise ValueError("marker outside ROI")
        elif event == "DECODE_BEGIN":
            if decode is not None or gemv is not None or record.get("decode_index") != expected_decode:
                raise ValueError("decode begin ordering mismatch")
            decode = expected_decode
        elif event == "DECODE_END":
            if decode is None or gemv is not None or record.get("decode_index") != decode:
                raise ValueError("decode end ordering mismatch")
            measured_steps += int(measured)
            expected_decode += 1
            decode = None
        elif event == "MEASURE_BEGIN":
            if measured or decode is not None or gemv is not None or record.get("decode_index") != expected_decode:
                raise ValueError("invalid measurement boundary")
            measured = True
        elif event == "PIM_GEMV_BEGIN":
            if gemv is not None or decode is None:
                raise ValueError("GEMV outside decode or nested")
            gemv = GemvMarker.from_json(record)
        elif event == "PIM_GEMV_END":
            if (gemv is None or record.get("invocation_id") != gemv.invocation_id
                    or current != gemv.cpu_instruction_index):
                raise ValueError("PIM pairing mismatch or CPU reference instructions leaked")
            gemv = None
        elif event == "ROI_END":
            if gemv is not None or decode is not None or not measured_steps:
                raise ValueError("incomplete measured decode ROI")
            ended = True
        else:
            raise ValueError(f"unknown marker {event!r}")
    if not ended or summary is None or summary.get("cpu_instructions") != position:
        raise ValueError("incomplete sidecar or CPU count mismatch")
    if summary.get("single_thread_violations") != 0 or summary.get("core_migrations") != 0:
        raise ValueError("trace violates strict 1C1T ownership")
    if (summary.get("collector_failed", False) or summary.get("application_exit_code", 0) != 0
            or not summary.get("roi_closed", True) or summary.get("trace_truncated", False)):
        raise ValueError("collector/application failed or ROI was truncated")
    if not all(name in meta.get("register_map", {}) for name in ("rsp", "rip", "rflags")):
        raise ValueError("missing branch-classification architectural registers")
    if any(r.get("event") == "PIM_GEMV_BEGIN" for r in records) and summary.get("suppressed_reference_instructions", 0) <= 0:
        raise ValueError("PIM reference instructions were not suppressed")
    return meta, records[1:-1], summary


def _register_mapping(ids: set[int], names: dict) -> dict[int, int]:
    # These three IDs are inspected by ChampSim's branch classifier. Reserve
    # them even when the collector did not see the corresponding register.
    result = {}
    for name, dense in (("rsp", 6), ("rflags", 25), ("rip", 26)):
        if name in names:
            full = _reg(names[name])
            if full in result:
                raise ValueError("special architectural register aliases")
            result[full] = dense
    available = iter(x for x in range(1, 256) if x not in (6, 25, 26))
    for full in sorted(ids):
        if full not in result:
            try:
                result[full] = next(available)
            except StopIteration as error:
                raise ValueError("more architectural registers than native RAT encoding") from error
    return result


def _events(cpu_path: str | Path, meta: dict, markers: list[dict], remap: dict[int, int]) -> Iterator[dict]:
    named = {name: remap[_reg(value)] for name, value in meta["register_map"].items()}
    cursor = 0
    count = 0
    for event in read_cpu_trace(cpu_path):
        count = event["cpu_instruction_index"]
        while cursor < len(markers) and markers[cursor]["cpu_instruction_index"] == count:
            marker = markers[cursor]
            if marker["event"] == "PIM_GEMV_BEGIN":
                yield from _retarget_pim_records(GemvMarker.from_json(marker), named)
            elif marker["event"] in ("DECODE_BEGIN", "DECODE_END", "MEASURE_BEGIN"):
                yield {"event": marker["event"], "decode_index": marker["decode_index"]}
            cursor += 1
        for field in ("source_registers", "destination_registers", "address_source_registers"):
            event[field] = list(dict.fromkeys(remap[_reg(r)] for r in event[field]))
        # Address operands are a prefix in the native core, do not rename them twice.
        event["source_registers"] = [r for r in event["source_registers"]
                                     if r not in event["address_source_registers"]]
        event.update(asid=1, core_id=meta["core_id"], thread_id=meta["thread_id"])
        yield event
        count += 1
    while cursor < len(markers) and markers[cursor]["cpu_instruction_index"] == count:
        marker = markers[cursor]
        if marker["event"] == "PIM_GEMV_BEGIN":
            yield from _retarget_pim_records(GemvMarker.from_json(marker), named)
        elif marker["event"] in ("DECODE_BEGIN", "DECODE_END", "MEASURE_BEGIN"):
            yield {"event": marker["event"], "decode_index": marker["decode_index"]}
        cursor += 1
    if cursor != len(markers):
        raise ValueError("marker beyond CPU trace")


def _scan(cpu_path: str | Path, meta: dict, markers: list[dict], summary: dict):
    """One CPU-file pass, then sidecar-only PIM lowering and phase accounting.

    At any sidecar marker, mixed event sequence equals its CPU index plus the
    number of already expanded PIM/support instructions. Sidecar order therefore
    preserves boundaries even when several markers share the same CPU index.
    No CPU events need retaining in memory or rereading merely to collect IDs.
    """
    ids = {_reg(value) for value in meta["register_map"].values()}
    vpns: set[int] = set()
    counts = Counter(cpu_instructions=0, pim_instructions=0, pim_support_instructions=0, total_instructions=0)
    opcodes = Counter()
    for event in read_cpu_trace(cpu_path):
        counts["cpu_instructions"] += 1
        counts["total_instructions"] += 1
        opcodes[event["cpu_opcode"]] += 1
        for field in ("source_registers", "destination_registers", "address_source_registers"):
            ids.update(event[field])
        vpns.add(event["pc"] // 4096)
        for access in event["memory_accesses"]:
            va, size = access["va"], access["bytes"]
            vpns.update(range(va // 4096, (va + size - 1) // 4096 + 1))
    if counts["cpu_instructions"] != summary["cpu_instructions"]:
        raise ValueError("CPU JSONL count does not match sidecar")
    remap = _register_mapping(ids, meta["register_map"])
    named = {name: remap[_reg(value)] for name, value in meta["register_map"].items()}
    windows = []
    boundary = None
    window = None
    expanded_prefix = 0
    previous_position = 0
    for marker in markers:
        position = marker["cpu_instruction_index"]
        if not previous_position <= position <= counts["cpu_instructions"]:
            raise ValueError("marker beyond CPU trace or out of order")
        previous_position = position
        kind = marker["event"]
        seq = position + expanded_prefix
        if kind == "MEASURE_BEGIN":
            boundary = seq
            continue
        if kind == "DECODE_BEGIN":
            window = {"decode_index": marker["decode_index"], "begin_event_seq": seq,
                      "phase": "warmup" if boundary is None else "measured"}
            continue
        if kind == "DECODE_END":
            window["end_event_seq"] = seq
            windows.append(window)
            window = None
            continue
        if kind == "PIM_GEMV_BEGIN":
            for event in _retarget_pim_records(GemvMarker.from_json(marker), named):
                counts[{"PIM_OP": "pim_instructions", "CPU_OP": "pim_support_instructions"}[event["event"]]] += 1
                counts["total_instructions"] += 1
                expanded_prefix += 1
                for va, size in _memory_intervals(event):
                    vpns.update(range(va // 4096, (va + size - 1) // 4096 + 1))
    if boundary is None or boundary >= counts["total_instructions"]:
        raise ValueError("empty measured region")
    return remap, sorted(vpns), dict(counts), windows, boundary, dict(opcodes)


def write_mixed_trace(cpu_path: str | Path, marker_path: str | Path, output: str | Path) -> dict:
    meta, markers, summary = read_markers(marker_path)
    remap, vpns, counts, windows, boundary, opcodes = _scan(cpu_path, meta, markers, summary)
    gemvs = [GemvMarker.from_json(r) for r in markers if r["event"] == "PIM_GEMV_BEGIN"]
    header = _header(meta, gemvs, summary)
    header.update(schema=SCHEMA, source_cpu_format="cpu-jsonl-v1; exact memory byte ranges",
                  physical_mapping_policy="deterministic-sorted-vpn-contiguous-4k-replay",
                  measurement_begin_event_seq=boundary, decode_windows=windows,
                  register_full_to_dense={str(k): v for k, v in remap.items()},
                  cpu_opcode_counts=opcodes,
                  measurement_policy="drain warmup in-flight work; retain cache/TLB/PSC and predictor state")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with _open_cpu_text(output, "w") as handle:
        for record in (header, _vm_map(vpns)):
            handle.write(json.dumps(record, separators=(",", ":")) + "\n")
        writers = {}
        seq = 0
        for event in _events(cpu_path, meta, markers, remap):
            if event["event"] in ("DECODE_BEGIN", "DECODE_END", "MEASURE_BEGIN"):
                continue
            event.update(event_seq=seq, rob_entries=1)
            _raw_dependency(event, writers, seq)
            handle.write(json.dumps(event, separators=(",", ":")) + "\n")
            seq += 1
    return dict(schema=SCHEMA, trace=str(output), **counts, mapped_4k_pages=len(vpns),
                pim_invocations=len(gemvs), decode_windows=windows,
                measurement_begin_event_seq=boundary, cpu_opcode_counts=opcodes)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu-trace", required=True, help="CPU JSONL; .gz suffix enables streaming gzip input")
    parser.add_argument("--markers", required=True)
    parser.add_argument("--output", required=True, help="Mixed JSONL; .gz suffix enables streaming gzip output")
    args = parser.parse_args()
    print(json.dumps(write_mixed_trace(args.cpu_trace, args.markers, args.output), indent=2))


if __name__ == "__main__":
    main()
