"""Explainable summaries and flat access exports for PIM GEMV traces."""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from .model import WeightLayout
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
    memory_segments: dict[str, int] = Counter()
    instruction_events: dict[str, int] = Counter()
    bytes_accessed: dict[str, int] = Counter()
    page_references: dict[str, int] = Counter()
    unique_pages: dict[str, set[tuple[int, int]]] = defaultdict(set)
    access_kinds: dict[str, Counter] = defaultdict(Counter)
    pages_per_instruction: dict[str, Counter] = defaultdict(Counter)
    for operation in operations:
        operands_in_instruction: set[str] = set()
        operation_pages: dict[str, set[tuple[int, int]]] = defaultdict(set)
        for footprint in operation.footprints:
            name = footprint.operand
            operands_in_instruction.add(name)
            memory_segments[name] += 1
            bytes_accessed[name] += footprint.length
            access_kinds[name][footprint.access] += 1
            page_references[name] += len(footprint.pages)
            unique_pages[name].update(
                (int(page["va_base"]), int(page["page_size"])) for page in footprint.pages
            )
            operation_pages[name].update(
                (int(page["va_base"]), int(page["page_size"])) for page in footprint.pages
            )
        for name in operands_in_instruction:
            instruction_events[name] += 1
            pages_per_instruction[name][len(operation_pages[name])] += 1

    plan = runtime.plan
    hw = plan.hardware
    if hw.weight_layout == WeightLayout.PACKED:
        layout_outer = "contiguous 32x32 tiles in (mb,kb) / M-major order"
        layout_inner = (
            "ordinary row-major inside each tile; PU p owns one 64B framework row, "
            "equivalently column p of the transposed ISA tile view"
        )
        matrix_pattern = (
            "one contiguous region of valid_rows*64 bytes per instruction (2048 bytes "
            "for a full tile); it contains the active PU lanes and scans monotonically "
            "under M-major lowering"
        )
        mapping_contract = (
            "fixed tile-lane contract: PU p reads tile_base+p*64; allocator/DRAM "
            "mapping must place those lanes in the PIM-reachable region"
        )
    else:
        layout_outer = (
            f"ordinary row-major W[M,lda], lda={runtime.buffers.weights.lda_elements} BF16; "
            "only the K tail is padded"
        )
        layout_inner = (
            "no tile reorder; each PU lane is one 64B strided framework-row segment "
            "and appears as one ISA-view column"
        )
        matrix_pattern = (
            "one matrix base operand per ISA instruction, expanded into valid_rows "
            "segments at base+pu_id*lda_bytes; these segments may cover many pages"
        )
        mapping_contract = (
            "stride-aware PIM-region mapping must route the 32 derived row segments to "
            "32 parallel PUs; this physical mapping is an explicit hardware assumption"
        )
    return {
        "schema": "pim-gemv-explain-v2",
        "problem": {"M": plan.problem.m, "K": plan.problem.k, "beta": plan.problem.beta},
        "layout": {
            "id": plan.hardware.layout,
            "variant": hw.weight_layout.value,
            "outer": layout_outer,
            "inner": layout_inner,
            "pu_mapping_contract": mapping_contract,
            "physical_dram_mapping": "out of scope; applied after VA-to-PA translation",
            "matrix_tile_bytes": plan.hardware.matrix_tile_bytes,
        },
        "lowering": {
            "m_tiles": plan.m_tiles,
            "k_tiles": plan.k_tiles,
            "instructions": plan.instruction_count,
            "order": plan.tile_order.value,
            "matrix_va": plan.manifest()["layout_formula"],
            "matrix_lane_va": "matrix_va + pu_id*matrix_row_stride_bytes",
            "vector_va": "vector_base + kb*64",
            "result_va": "result_base + mb*64",
            "phase_counts": dict(Counter(op.phase for op in operations)),
        },
        "patterns": {
            "matrix": matrix_pattern,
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
                "instructions_touching_operand": instruction_events[name],
                "segments": memory_segments[name],
                "access_kinds": dict(access_kinds[name]),
                "bytes": bytes_accessed[name],
                "page_references": page_references[name],
                "unique_pages": len(unique_pages[name]),
                "unique_pages_per_instruction_histogram": {
                    str(count): frequency
                    for count, frequency in sorted(pages_per_instruction[name].items())
                },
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
                "matrix_row_stride_bytes": op.matrix_row_stride_bytes,
                "active_pu_lanes": len(op.pu_lanes),
                "matrix_segments": sum(
                    1 for fp in op.footprints if fp.operand == "matrix"
                ),
                "vector_offset": op.address_derivation["vector"]["offset"],
                "result_offset": op.address_derivation["result"]["offset"],
                "actual_memory_operands": sorted({fp.operand for fp in op.footprints}),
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
        "weight_layout",
        "matrix_row_stride_bytes",
        "operand",
        "access",
        "segment_index",
        "pu_id",
        "logical_row",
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
                            "weight_layout": operation.weight_layout,
                            "matrix_row_stride_bytes": operation.matrix_row_stride_bytes,
                            "operand": footprint.operand,
                            "access": footprint.access,
                            "segment_index": footprint.segment_index,
                            "pu_id": footprint.pu_id,
                            "logical_row": footprint.logical_row,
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
