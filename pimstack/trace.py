"""Stable JSONL trace schema for architectural replay and analysis."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .runtime import BoundOperation, PIMRuntime
from .vm import MappingSegment, PageTable


@dataclass
class TraceData:
    header: dict
    plan: dict
    vm_maps: list[dict]
    operations: list[dict]
    cpu_memory: list[dict]

    @property
    def page_table(self) -> PageTable:
        segments: list[MappingSegment] = []
        for event in self.vm_maps:
            for raw in event["segments"]:
                segments.append(
                    MappingSegment(
                        allocation=raw["allocation"],
                        va_base=int(raw["va_base"]),
                        length=int(raw["length"]),
                        page_size=int(raw["page_size"]),
                        pa_base=int(raw["pa_base"]),
                    )
                )
        return PageTable(segments)


def _write_lines(path: Path, records: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True))
            handle.write("\n")


def trace_records(runtime: PIMRuntime) -> Iterable[dict]:
    yield {
        "event": "TRACE_HEADER",
        "schema": "pim-gemv-trace-v4",
        "address_mode": runtime.address_mode.value,
        "page_policy": runtime.page_policy.value,
        "asid": runtime.asid,
        "scope": "steady-state PIM GEMV macro-instruction memory footprints",
        "note": (
            "va drives architectural replay; host_va proves real process allocation; "
            "row-major matrix lane VAs are derived from base+pu*lda_bytes; physical "
            "DRAM channel/bank mapping is intentionally out of scope"
        ),
    }
    yield {"event": "PIM_PLAN", **runtime.plan.manifest()}

    by_allocation: dict[str, list[MappingSegment]] = {}
    for segment in runtime.mapping_segments:
        by_allocation.setdefault(segment.allocation, []).append(segment)
    for name, allocation in runtime.allocations.items():
        yield {
            "event": "VM_MAP",
            "allocation": name,
            "asid": runtime.asid,
            "va_base": allocation.va,
            "va_hex": hex(allocation.va),
            "host_va": allocation.host_va,
            "host_va_hex": hex(allocation.host_va),
            "length": allocation.length,
            "page_policy": runtime.page_policy.value,
            "segments": [segment.to_json() for segment in by_allocation[name]],
        }
    for operation in runtime.iter_operations():
        yield operation.to_json()


def write_trace(runtime: PIMRuntime, path: str | Path) -> Path:
    output = Path(path)
    _write_lines(output, trace_records(runtime))
    return output


def read_trace(path: str | Path) -> TraceData:
    header: dict | None = None
    plan: dict | None = None
    vm_maps: list[dict] = []
    operations: list[dict] = []
    cpu_memory: list[dict] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            event = record.get("event")
            if event == "TRACE_HEADER":
                header = record
            elif event == "PIM_PLAN":
                plan = record
            elif event == "VM_MAP":
                vm_maps.append(record)
            elif event == "PIM_OP":
                operations.append(record)
            elif event == "CPU_MEM":
                cpu_memory.append(record)
            else:
                raise ValueError(f"unknown event {event!r} at line {line_number}")
    if header is None or plan is None:
        raise ValueError("trace is missing TRACE_HEADER or PIM_PLAN")
    return TraceData(header, plan, vm_maps, operations, cpu_memory)
