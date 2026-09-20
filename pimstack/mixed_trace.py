"""Stage 5 single-core/single-thread CPU+PIM trace normalization.

The Pin tool writes ordinary CPU instructions in the upstream 64-byte
``input_instr`` format and writes PIM markers to a JSONL sidecar.  Reference
GEMV instructions are deliberately absent from the CPU stream.  This module
validates that contract and replaces each marker pair with the architectural
PIM lowering already used by the v8 compute-slice generator.

This is a trace-construction layer, not an Xeon physical-address oracle.  The
output uses an explicit deterministic 4 KiB replay mapping so runs are
repeatable while preserving VA page identity and page offsets.
"""

from __future__ import annotations

import copy
import json
import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

from .isa import instruction_records
from .model import GemvProblem, HardwareContext
from .plan import compile_plan
from .runtime import PIMRuntime, allocate_runtime_buffers


MIXED_SCHEMA = "pim-mixed-trace-v9"
MARKER_SCHEMA = "pim-marker-sidecar-v1"
CPU_TRACE_RECORD = struct.Struct("<QBB2B4B2Q4Q")
PAGE_SIZE = 4096
REPLAY_PA_BASE = 0x1_0000_0000


@dataclass(frozen=True)
class GemvMarker:
    invocation_id: int
    cpu_instruction_index: int
    core_id: int
    thread_id: int
    matrix_va: int
    vector_va: int
    result_va: int
    m: int
    k: int
    ldm_elements: int
    accumulator_pairs: int
    beta: int
    result_dtype: str

    @classmethod
    def from_json(cls, value: dict) -> "GemvMarker":
        fields = {
            "invocation_id",
            "cpu_instruction_index",
            "core_id",
            "thread_id",
            "matrix_va",
            "vector_va",
            "result_va",
            "m",
            "k",
            "ldm_elements",
            "accumulator_pairs",
            "beta",
        }
        missing = fields - value.keys()
        if missing:
            raise ValueError(f"PIM_GEMV_BEGIN missing fields: {sorted(missing)}")
        if "result_dtype" not in value:
            raise ValueError("PIM_GEMV_BEGIN missing result_dtype")
        result = cls(
            **{name: int(value[name]) for name in fields},
            result_dtype=str(value["result_dtype"]),
        )
        if result.m <= 0 or result.k <= 0:
            raise ValueError("GEMV M and K must be positive")
        if result.ldm_elements < result.m or result.ldm_elements % 32:
            raise ValueError("column-major LDM must be >= M and a multiple of 32")
        if not 1 <= result.accumulator_pairs <= 15:
            raise ValueError("accumulator_pairs must be in [1, 15]")
        if result.beta not in (0, 1):
            raise ValueError("beta must be 0 or 1")
        if result.result_dtype not in ("bf16", "fp32"):
            raise ValueError("result_dtype must be bf16 or fp32")
        for name in ("matrix_va", "vector_va", "result_va"):
            if getattr(result, name) & 1:
                raise ValueError(f"{name} must be BF16 aligned")
        return result


def _jsonl(path: str | Path) -> list[dict]:
    records: list[dict] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(f"invalid marker JSON at line {line_number}") from error
    return records


def read_cpu_trace(path: str | Path) -> Iterator[dict]:
    """Decode the uncompressed upstream ChampSim ``input_instr`` stream."""

    with Path(path).open("rb") as handle:
        index = 0
        while raw := handle.read(CPU_TRACE_RECORD.size):
            if len(raw) != CPU_TRACE_RECORD.size:
                raise ValueError("truncated 64-byte CPU trace record")
            values = CPU_TRACE_RECORD.unpack(raw)
            ip, is_branch, branch_taken = values[:3]
            dst_regs = [int(x) for x in values[3:5] if x]
            src_regs = [int(x) for x in values[5:9] if x]
            dst_mem = [int(x) for x in values[9:11] if x]
            src_mem = [int(x) for x in values[11:15] if x]
            yield {
                "event": "CPU_INSTR",
                "cpu_instruction_index": index,
                "pc": int(ip),
                "is_branch": bool(is_branch),
                "branch_taken": bool(branch_taken),
                "source_registers": src_regs,
                "destination_registers": dst_regs,
                "source_memory": src_mem,
                "destination_memory": dst_mem,
            }
            index += 1


def read_marker_sidecar(path: str | Path) -> tuple[dict, list[GemvMarker], dict]:
    records = _jsonl(path)
    if not records or records[0].get("event") != "TRACE_META":
        raise ValueError("marker sidecar must start with TRACE_META")
    meta = records[0]
    if meta.get("schema") != MARKER_SCHEMA:
        raise ValueError(f"expected marker schema {MARKER_SCHEMA}")
    if not meta.get("strict_single_thread"):
        raise ValueError("Stage 5.1 requires strict_single_thread=true")
    if int(meta.get("trace_record_bytes", 0)) != CPU_TRACE_RECORD.size:
        raise ValueError("CPU trace record size does not match input_instr")
    if int(meta.get("cores", 0)) != 1 or int(meta.get("threads", 0)) != 1:
        raise ValueError("Stage 5.1 accepts exactly one core and one thread")

    stack: list[GemvMarker] = []
    markers: list[GemvMarker] = []
    roi_begin: dict | None = None
    roi_end: dict | None = None
    summary: dict | None = None
    for record in records[1:]:
        event = record.get("event")
        if event == "ROI_BEGIN":
            if roi_begin is not None:
                raise ValueError("nested or repeated ROI_BEGIN")
            roi_begin = record
        elif event == "PIM_GEMV_BEGIN":
            if roi_begin is None or roi_end is not None or stack:
                raise ValueError("invalid PIM_GEMV_BEGIN nesting")
            marker = GemvMarker.from_json(record)
            stack.append(marker)
            markers.append(marker)
        elif event == "PIM_GEMV_END":
            if not stack:
                raise ValueError("PIM_GEMV_END without begin")
            begin = stack.pop()
            if int(record.get("invocation_id", -1)) != begin.invocation_id:
                raise ValueError("PIM marker invocation mismatch")
            if int(record.get("cpu_instruction_index", -1)) != begin.cpu_instruction_index:
                raise ValueError("CPU reference instructions leaked into the trace")
        elif event == "ROI_END":
            if roi_begin is None or roi_end is not None or stack:
                raise ValueError("invalid ROI_END")
            roi_end = record
        elif event == "TRACE_SUMMARY":
            summary = record
        else:
            raise ValueError(f"unknown marker event {event!r}")

    if roi_begin is None or roi_end is None or stack or summary is None:
        raise ValueError("incomplete marker sidecar")
    if int(summary.get("single_thread_violations", -1)) != 0:
        raise ValueError("trace contains non-owner application-thread instructions")
    if int(summary.get("core_migrations", -1)) != 0:
        raise ValueError("trace owner migrated between cores")
    if int(summary.get("cpu_instructions", -1)) != int(roi_end["cpu_instruction_index"]):
        raise ValueError("marker summary CPU instruction count mismatch")
    if not markers:
        raise ValueError("trace contains no PIM GEMV invocation")
    if int(summary.get("suppressed_reference_instructions", 0)) <= 0:
        raise ValueError("no CPU reference instructions were suppressed")
    positions = [marker.cpu_instruction_index for marker in markers]
    if positions != sorted(positions):
        raise ValueError("PIM markers are not in program order")
    return meta, markers, summary


def _register_id(name: str, register_map: dict[str, int]) -> int:
    if name not in register_map:
        raise ValueError(f"marker sidecar lacks architectural register {name}")
    value = int(register_map[name])
    if not 0 < value < 256:
        raise ValueError(f"invalid ChampSim register id for {name}: {value}")
    return value


def _retarget_pim_records(marker: GemvMarker, register_map: dict[str, int]) -> list[dict]:
    problem = GemvProblem(marker.m, marker.k, beta=float(marker.beta))
    hardware = HardwareContext(pacc_registers=marker.accumulator_pairs)
    plan = compile_plan(problem, hardware)
    buffers = allocate_runtime_buffers(problem, hardware, trace_only=True)
    runtime = PIMRuntime(plan, buffers, asid=1)
    old_result_base = runtime.allocations["result"].va
    records: list[dict] = []

    for template in instruction_records(runtime):
        record = copy.deepcopy(template)
        record.pop("register_dependencies", None)
        record.pop("footprints", None)
        record["core_id"] = marker.core_id
        record["thread_id"] = marker.thread_id
        record["asid"] = 1
        record["invocation_id"] = marker.invocation_id
        record["origin"] = "PIM marker expansion; CPU reference region removed"
        record["source_registers"] = [
            _register_id(str(name), register_map) for name in record["source_registers"]
        ]
        record["destination_registers"] = [
            _register_id(str(name), register_map)
            for name in record["destination_registers"]
        ]

        if record["event"] == "PIM_OP":
            mb = int(record["mb"])
            kb = int(record["kb"])
            matrix_va = marker.matrix_va + (
                kb * hardware.tile_k * marker.ldm_elements
                + mb * hardware.tile_m
            ) * 2
            vector_va = marker.vector_va + mb * hardware.vector_tile_bytes
            stride = marker.ldm_elements * 2
            record["matrix_va"] = matrix_va
            record["vector_va"] = vector_va
            record["matrix_column_stride_bytes"] = stride
            record["address_inputs"] = {
                "r8": matrix_va,
                "r9": vector_va,
                "r10": stride,
            }
            record["address_source_registers"] = [
                _register_id(name, register_map) for name in ("r8", "r9", "r10")
            ]
            # These host pointers belong to the temporary lowering buffers, not
            # to the captured application.  Keeping them makes two equivalent
            # streaming passes differ with allocator placement.
            for key in ("pu_columns", "address_derivation", "dynamic_instance",
                        "matrix_host_va", "vector_host_va"):
                record.pop(key, None)
        else:
            record["address_source_registers"] = []
            if marker.result_dtype == "fp32" and record["operation"] in (
                "VCVTNE2PS2BF16",
                "VMOVDQU16",
            ):
                pass
            elif record.get("result_va") is not None:
                offset = int(record["result_va"]) - old_result_base
                record["result_va"] = marker.result_va + offset
                record["address_source_registers"] = [
                    _register_id("r11", register_map)
                ]
        records.append(record)

    if marker.result_dtype == "fp32":
        fp32_records: list[dict] = []
        for record in records:
            if record["event"] != "CPU_OP" or record["operation"] not in (
                "VCVTNE2PS2BF16",
                "VMOVDQU16",
            ):
                fp32_records.append(record)
                continue
            if record["operation"] == "VCVTNE2PS2BF16":
                continue
            slot = int(record["slot"])
            kb = int(record["kb"])
            valid_outputs = int(record["valid_outputs"])
            for half in range(2):
                valid_lanes = min(16, max(0, valid_outputs - 16 * half))
                if not valid_lanes:
                    continue
                store = copy.deepcopy(record)
                register = _register_id(f"zmm{2 * slot + half}", register_map)
                result_va = marker.result_va + kb * 32 * 4 + half * 16 * 4
                store.update(
                    operation="VMOVUPS",
                    source_registers=[register],
                    destination_registers=[],
                    address_source_registers=[_register_id("r11", register_map)],
                    result_va=result_va,
                    valid_lanes=valid_lanes,
                    memory_bytes=valid_lanes * 4,
                    asm=f"vmovups [{result_va:#x}], zmm{2 * slot + half}",
                    result_storage="fp32",
                )
                fp32_records.append(store)
        records = fp32_records
    return records


def _raw_dependency(
    event: dict, last_writer: dict[int, int], event_seq: int
) -> None:
    sources = list(event.get("source_registers", [])) + list(
        event.get("address_source_registers", [])
    )
    seen: set[int] = set()
    dependencies: list[dict] = []
    for register in sources:
        register = int(register)
        if register in seen:
            continue
        seen.add(register)
        if register in last_writer:
            dependencies.append(
                {
                    "register": register,
                    "predecessor_event_seq": last_writer[register],
                    "kind": "true-RAW",
                }
            )
    event["register_dependencies"] = dependencies
    for register in event.get("destination_registers", []):
        last_writer[int(register)] = event_seq


def _raw_dependencies(events: list[dict]) -> None:
    last_writer: dict[int, int] = {}
    for event in events:
        _raw_dependency(event, last_writer, int(event["event_seq"]))


def _memory_intervals(event: dict) -> Iterable[tuple[int, int]]:
    if event["event"] == "CPU_INSTR":
        for address in event["source_memory"] + event["destination_memory"]:
            yield int(address), 1
        yield int(event["pc"]), 1
    elif event["event"] == "PIM_OP":
        stride = int(event["matrix_column_stride_bytes"])
        for column in range(int(event["valid_outputs"])):
            yield int(event["matrix_va"]) + column * stride, 64
        yield int(event["vector_va"]), 64
    elif event.get("result_va") is not None:
        if event["operation"] == "VPMOVZXWD":
            yield int(event["result_va"]), 2 * int(event["valid_lanes"])
        elif event["operation"] == "VMOVDQU16":
            yield int(event["result_va"]), 2 * int(event["valid_outputs"])
        elif event["operation"] == "VMOVUPS":
            yield int(event["result_va"]), 4 * int(event["valid_lanes"])


def _mapped_vpns(events: list[dict]) -> list[int]:
    vpns: set[int] = set()
    for event in events:
        for va, length in _memory_intervals(event):
            if length <= 0:
                continue
            first = va // PAGE_SIZE
            last = (va + length - 1) // PAGE_SIZE
            vpns.update(range(first, last + 1))
    return sorted(vpns)


def _vm_map(vpns: list[int], asid: int = 1) -> dict:
    segments: list[dict] = []
    run_start = 0
    for index in range(1, len(vpns) + 1):
        if index < len(vpns) and vpns[index] == vpns[index - 1] + 1:
            continue
        first_vpn = vpns[run_start]
        pages = index - run_start
        segments.append(
            {
                "allocation": "mixed-first-touch-replay",
                "va_base": first_vpn * PAGE_SIZE,
                "pa_base": REPLAY_PA_BASE + run_start * PAGE_SIZE,
                "length": pages * PAGE_SIZE,
                "page_size": PAGE_SIZE,
            }
        )
        run_start = index
    return {
        "event": "VM_MAP",
        "allocation": "mixed-first-touch-replay",
        "asid": asid,
        "page_policy": "4k",
        "segments": segments,
    }


def _source(
    cpu_trace: str | Path, marker_sidecar: str | Path
) -> tuple[dict, list[GemvMarker], dict]:
    meta, markers, summary = read_marker_sidecar(marker_sidecar)
    trace_bytes = Path(cpu_trace).stat().st_size
    if trace_bytes % CPU_TRACE_RECORD.size:
        raise ValueError("truncated 64-byte CPU trace record")
    if trace_bytes // CPU_TRACE_RECORD.size != int(summary["cpu_instructions"]):
        raise ValueError("binary CPU trace count does not match marker summary")
    return meta, markers, summary


def _interleaved_events(
    cpu_trace: str | Path, meta: dict, markers: list[GemvMarker]
) -> Iterator[dict]:
    register_map = {str(k): int(v) for k, v in meta.get("register_map", {}).items()}
    by_position: dict[int, list[GemvMarker]] = {}
    for marker in markers:
        by_position.setdefault(marker.cpu_instruction_index, []).append(marker)

    position = 0
    for record in read_cpu_trace(cpu_trace):
        for marker in by_position.get(position, []):
            yield from _retarget_pim_records(marker, register_map)
        record.update(
            core_id=int(meta["core_id"]),
            thread_id=int(meta["thread_id"]),
            asid=1,
            origin="Pin CPU instruction outside PIM reference region",
            address_source_registers=[],
        )
        yield record
        position += 1
    for marker in by_position.get(position, []):
        yield from _retarget_pim_records(marker, register_map)
    if any(marker.cpu_instruction_index > position for marker in markers):
        raise ValueError("PIM marker position is outside CPU trace")


def _header(meta: dict, markers: list[GemvMarker], summary: dict) -> dict:
    return {
        "event": "TRACE_HEADER",
        "schema": MIXED_SCHEMA,
        "cores": 1,
        "threads": 1,
        "core_id": int(meta["core_id"]),
        "thread_id": int(meta["thread_id"]),
        "asid": 1,
        "page_policy": "4k",
        "physical_mapping_policy": "deterministic-first-touch-contiguous-4k-replay",
        "scope": "full CPU ROI with CPU reference GEMV regions replaced by architectural PIM lowering",
        "pim_lowering_scope": "PIM/ZMM compute slice inserted at whole-GEMV marker",
        "omitted_pim_support": [
            "per-PIM dynamic GPR address-update instructions",
            "mask/config setup instructions",
        ],
        "source_cpu_format": "ChampSim input_instr, 64 bytes",
        "cpu_reference_instructions_suppressed": int(
            summary["suppressed_reference_instructions"]
        ),
        "pim_invocations": len(markers),
        "result_storage_modes": sorted({marker.result_dtype for marker in markers}),
        "note": "Replay PA mapping is an explicit experiment model, not measured Xeon physical placement.",
    }


def _scan(
    cpu_trace: str | Path, meta: dict, markers: list[GemvMarker]
) -> tuple[list[int], dict[str, int]]:
    vpns: set[int] = set()
    counts = {"cpu_instructions": 0, "pim_instructions": 0,
              "pim_support_instructions": 0, "total_instructions": 0}
    for event in _interleaved_events(cpu_trace, meta, markers):
        counts["total_instructions"] += 1
        if event["event"] == "CPU_INSTR":
            counts["cpu_instructions"] += 1
        elif event["event"] == "PIM_OP":
            counts["pim_instructions"] += 1
        elif event["event"] == "CPU_OP":
            counts["pim_support_instructions"] += 1
        for va, length in _memory_intervals(event):
            if length <= 0:
                continue
            first = va // PAGE_SIZE
            last = (va + length - 1) // PAGE_SIZE
            vpns.update(range(first, last + 1))
    return sorted(vpns), counts


def scan_mixed_trace(cpu_trace: str | Path, marker_sidecar: str | Path) -> dict:
    """Validate and count a real trace without materializing multi-GB JSONL."""

    meta, markers, summary = _source(cpu_trace, marker_sidecar)
    vpns, counts = _scan(cpu_trace, meta, markers)
    return {
        "schema": MIXED_SCHEMA,
        **counts,
        "pim_invocations": len(markers),
        "suppressed_reference_instructions": int(
            summary["suppressed_reference_instructions"]
        ),
        "mapped_4k_pages": len(vpns),
        "single_thread_violations": int(summary["single_thread_violations"]),
        "core_migrations": int(summary["core_migrations"]),
        "core_id": int(meta["core_id"]),
        "thread_id": int(meta["thread_id"]),
    }


def build_mixed_trace(cpu_trace: str | Path, marker_sidecar: str | Path) -> list[dict]:
    """Build an in-memory trace for tests and small workloads."""

    meta, markers, summary = _source(cpu_trace, marker_sidecar)
    events = list(_interleaved_events(cpu_trace, meta, markers))

    for event_seq, event in enumerate(events):
        event["event_seq"] = event_seq
        event["rob_entries"] = 1
    _raw_dependencies(events)
    vpns = _mapped_vpns(events)
    return [_header(meta, markers, summary), _vm_map(vpns), *events]


def write_mixed_trace(
    cpu_trace: str | Path, marker_sidecar: str | Path, output: str | Path
) -> dict:
    meta, markers, summary = _source(cpu_trace, marker_sidecar)
    vpns, counts = _scan(cpu_trace, meta, markers)
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in (_header(meta, markers, summary), _vm_map(vpns)):
            handle.write(json.dumps(record, sort_keys=True, ensure_ascii=False))
            handle.write("\n")
        last_writer: dict[int, int] = {}
        for event_seq, event in enumerate(
            _interleaved_events(cpu_trace, meta, markers)
        ):
            event["event_seq"] = event_seq
            event["rob_entries"] = 1
            _raw_dependency(event, last_writer, event_seq)
            handle.write(json.dumps(event, sort_keys=True, ensure_ascii=False))
            handle.write("\n")
    return {
        "trace": str(path),
        "schema": MIXED_SCHEMA,
        **counts,
        "mapped_4k_pages": len(vpns),
    }
