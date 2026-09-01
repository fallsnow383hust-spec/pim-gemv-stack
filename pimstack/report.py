"""Explainable summaries and flat access exports for PIM GEMV traces."""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from .runtime import PIMRuntime


def _delta_histogram(values: list[int]) -> dict[str, int]:
    deltas = Counter(right - left for left, right in zip(values, values[1:]))
    return {str(delta): count for delta, count in sorted(deltas.items())}


def analyze_runtime(runtime: PIMRuntime, *, examples: int = 32) -> dict:
    operations = list(runtime.iter_operations())
    operand_addresses = {
        "matrix": [op.matrix_va for op in operations],
        "vector": [op.vector_va for op in operations],
        "result": [op.result_va for op in operations],
    }
    memory_events: dict[str, int] = Counter()
    bytes_accessed: dict[str, int] = Counter()
    page_references: dict[str, int] = Counter()
    unique_pages: dict[str, set[tuple[int, int]]] = defaultdict(set)
    access_kinds: dict[str, Counter] = defaultdict(Counter)
    for operation in operations:
        for footprint in operation.footprints:
            name = footprint.operand
            memory_events[name] += 1
            bytes_accessed[name] += footprint.length
            access_kinds[name][footprint.access] += 1
            page_references[name] += len(footprint.pages)
            unique_pages[name].update(
                (int(page["va_base"]), int(page["page_size"])) for page in footprint.pages
            )

    plan = runtime.plan
    return {
        "schema": "pim-gemv-explain-v1",
        "problem": {"M": plan.problem.m, "K": plan.problem.k, "beta": plan.problem.beta},
        "layout": {
            "id": plan.hardware.layout,
            "outer": "contiguous 32x32 tiles in (mb,kb) / M-major order",
            "inner": "ordinary row-major within each 32x32 tile",
            "physical_dram_mapping": "out of scope; applied after VA-to-PA translation",
            "matrix_tile_bytes": plan.hardware.matrix_tile_bytes,
        },
        "lowering": {
            "m_tiles": plan.m_tiles,
            "k_tiles": plan.k_tiles,
            "instructions": plan.instruction_count,
            "order": plan.tile_order.value,
            "matrix_va": "packed_base + (mb*K_tiles + kb)*2048",
            "vector_va": "vector_base + kb*64",
            "result_va": "result_base + mb*64",
            "phase_counts": dict(Counter(op.phase for op in operations)),
        },
        "patterns": {
            "matrix": (
                "one 2048-byte packed tile per instruction; monotonically scans the "
                "packed allocation under M-major lowering"
            ),
            "vector": (
                "one 64-byte K chunk per instruction; scans K then resets when mb advances"
            ),
            "result": (
                "one 64-byte M chunk is named by every instruction; memory is read only "
                "for beta=1 initialization and written only by FINAL/SINGLE"
            ),
        },
        "operand_address_deltas": {
            name: _delta_histogram(values) for name, values in operand_addresses.items()
        },
        "memory_footprint": {
            name: {
                "events": memory_events[name],
                "access_kinds": dict(access_kinds[name]),
                "bytes": bytes_accessed[name],
                "page_references": page_references[name],
                "unique_pages": len(unique_pages[name]),
            }
            for name in ("matrix", "vector", "result")
        },
        "assembly_trace_correlation": [
            {
                "seq": op.seq,
                "pc_hex": hex(op.pc),
                "asm": op.asm,
                "mb": op.mb,
                "kb": op.kb,
                "matrix_offset": op.address_derivation["matrix"]["offset"],
                "vector_offset": op.address_derivation["vector"]["offset"],
                "result_offset": op.address_derivation["result"]["offset"],
                "actual_memory_operands": [fp.operand for fp in op.footprints],
            }
            for op in operations[:examples]
        ],
        "page_policy": runtime.page_policy.value,
        "address_mode": runtime.address_mode.value,
        "asid": runtime.asid,
    }


def write_analysis(runtime: PIMRuntime, path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(analyze_runtime(runtime), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return output


def write_access_csv(runtime: PIMRuntime, path: str | Path) -> Path:
    """Write one row per operand-page intersection for simple server analysis."""

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "seq",
        "pc",
        "phase",
        "mb",
        "kb",
        "cfg_id",
        "valid_m",
        "valid_k",
        "operand",
        "access",
        "va",
        "allocation_offset",
        "length",
        "page_size",
        "vpn",
        "vpn_4k",
        "page_offset",
        "bytes_in_page",
        "pml4",
        "pdp",
        "pd",
        "pt",
        "terminal_level",
        "terminal_pte_line",
        "terminal_pte_slot",
    ]
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for operation in runtime.iter_operations():
            for footprint in operation.footprints:
                for page in footprint.pages:
                    indices = page["page_table"]
                    writer.writerow(
                        {
                            "seq": operation.seq,
                            "pc": hex(operation.pc),
                            "phase": operation.phase,
                            "mb": operation.mb,
                            "kb": operation.kb,
                            "cfg_id": operation.cfg_id,
                            "valid_m": operation.valid_rows,
                            "valid_k": operation.valid_cols,
                            "operand": footprint.operand,
                            "access": footprint.access,
                            "va": hex(footprint.va),
                            "allocation_offset": footprint.allocation_offset,
                            "length": footprint.length,
                            "page_size": page["page_size"],
                            "vpn": page["vpn"],
                            "vpn_4k": page["vpn_4k"],
                            "page_offset": page["page_offset"],
                            "bytes_in_page": page["bytes"],
                            "pml4": indices["pml4"],
                            "pdp": indices["pdp"],
                            "pd": indices["pd"],
                            "pt": indices["pt"],
                            "terminal_level": indices["terminal_level"],
                            "terminal_pte_line": indices["terminal_pte_line"],
                            "terminal_pte_slot": indices["terminal_pte_slot"],
                        }
                    )
    return output
