"""Stable JSONL trace schema for architectural replay and analysis."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .runtime import PIMRuntime
from .isa import TRACE_SCHEMA, instruction_records
from .vm import MappingSegment, PageTable


@dataclass
class TraceData:
    header: dict
    plan: dict
    vm_maps: list[dict]
    operations: list[dict]
    arch_operations: list[dict]
    events: list[dict]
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
        "schema": TRACE_SCHEMA,
        "address_mode": runtime.address_mode.value,
        "page_policy": runtime.page_policy.value,
        "asid": runtime.asid,
        "scope": "ZMM-pair compute slice; not a full CPU instruction trace",
        "omitted_cpu_work": ["loop branches", "GPR address arithmetic", "mask/config setup", "other LLM kernels"],
        "tail_memory_contract": runtime.plan.manifest()["tail_memory_contract"],
        "note": (
            "A[M,K] uses ordinary column-major VA layout with padded LDM; "
            "PU j owns tile column j; PIM_OP has matrix/vector VAs only and "
            "updates two existing ZMM registers; CPU_OP events initialize, convert "
            "and store the result; ground-truth footprints are for validation only; "
            "physical DRAM channel/bank mapping is intentionally out of scope"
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
    yield from instruction_records(runtime)


def write_trace(runtime: PIMRuntime, path: str | Path) -> Path:
    output = Path(path)
    _write_lines(output, trace_records(runtime))
    return output


def read_trace(path: str | Path) -> TraceData:
    header: dict | None = None
    plan: dict | None = None
    vm_maps: list[dict] = []
    operations: list[dict] = []
    arch_operations: list[dict] = []
    events: list[dict] = []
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
                events.append(record)
            elif event in ("ARCH_REG_OP", "CPU_OP"):
                arch_operations.append(record)
                events.append(record)
            elif event == "CPU_MEM":
                cpu_memory.append(record)
                events.append(record)
            else:
                raise ValueError(f"unknown event {event!r} at line {line_number}")
    if header is None or plan is None:
        raise ValueError("trace is missing TRACE_HEADER or PIM_PLAN")
    # Preserve file order so validation detects reordered/dropped records.
    if header.get("schema") != TRACE_SCHEMA:
        events.sort(key=lambda item: int(item.get("event_seq", 0)))
    return TraceData(
        header,
        plan,
        vm_maps,
        operations,
        arch_operations,
        events,
        cpu_memory,
    )
