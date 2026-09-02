"""Explainable summaries and flat exports for architectural-PACC GEMV traces."""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from .model import WeightLayout
from .runtime import BoundArchitecturalOperation, BoundOperation, PIMRuntime


def _delta_histogram(values: list[int]) -> dict[str, int]:
    deltas = Counter(right - left for left, right in zip(values, values[1:]))
    return {str(delta): count for delta, count in sorted(deltas.items())}


def analyze_runtime(runtime: PIMRuntime, *, examples: int = 32) -> dict:
    operations = list(runtime.iter_operations())
    events = list(runtime.iter_events())
    result_events = [
        event
        for event in events
        if isinstance(event, BoundArchitecturalOperation) and event.result_va is not None
    ]
    operand_addresses = {
        "matrix": [op.matrix_va for op in operations],
        "vector": [op.vector_va for op in operations],
        "result": [int(event.result_va) for event in result_events],
    }
    memory_segments: dict[str, int] = Counter()
    instruction_events: dict[str, int] = Counter()
    bytes_accessed: dict[str, int] = Counter()
    page_references: dict[str, int] = Counter()
    unique_pages: dict[str, set[tuple[int, int]]] = defaultdict(set)
    access_kinds: dict[str, Counter] = defaultdict(Counter)
    pages_per_instruction: dict[str, Counter] = defaultdict(Counter)
    pc_operand_segment_vas: dict[tuple[int, str], list[int]] = defaultdict(list)
    for event in events:
        operands_in_instruction: set[str] = set()
        event_pages: dict[str, set[tuple[int, int]]] = defaultdict(set)
        for footprint in event.footprints:
            name = footprint.operand
            operands_in_instruction.add(name)
            memory_segments[name] += 1
            bytes_accessed[name] += footprint.length
            access_kinds[name][footprint.access] += 1
            page_references[name] += len(footprint.pages)
            pages = {
                (int(page["va_base"]), int(page["page_size"]))
                for page in footprint.pages
            }
            unique_pages[name].update(pages)
            event_pages[name].update(pages)
            pc_operand_segment_vas[(event.pc, name)].append(footprint.va)
        for name in operands_in_instruction:
            instruction_events[name] += 1
            pages_per_instruction[name][len(event_pages[name])] += 1

    plan = runtime.plan
    hw = plan.hardware
    if hw.weight_layout == WeightLayout.PACKED:
        layout_outer = "contiguous 32x32 tiles in (mb,kb) M-major order"
        matrix_pattern = (
            "one contiguous valid_rows*64B matrix region per PIM instruction; "
            "2048B for a full tile"
        )
    else:
        layout_outer = (
            f"ordinary row-major W[M,lda], lda={runtime.buffers.weights.lda_elements} "
            "BF16 with K-tail padding"
        )
        matrix_pattern = (
            "one matrix base per PIM instruction, expanded to valid_rows 64B "
            "segments at matrix_row_stride_bytes"
        )

    event_counts = Counter(
        "PIM_OP" if isinstance(event, BoundOperation) else event.operation
        for event in events
    )
    pc_counts = Counter(hex(event.pc) for event in events)
    return {
        "schema": "pim-gemv-explain-v4",
        "problem": {"M": plan.problem.m, "K": plan.problem.k, "beta": plan.problem.beta},
        "layout": {
            "id": hw.layout,
            "variant": hw.weight_layout.value,
            "outer": layout_outer,
            "physical_dram_mapping": "out of scope; applied after VA-to-PA translation",
            "matrix_tile_bytes": hw.matrix_tile_bytes,
        },
        "register_contract": plan.manifest()["register_semantics"],
        "lowering": {
            "m_tiles": plan.m_tiles,
            "k_tiles": plan.k_tiles,
            "pim_instructions": plan.instruction_count,
            "architectural_instructions": plan.architectural_instruction_count,
            "order": plan.tile_order.value,
            "pim_static_site_pc": hex(plan.static_pc),
            "pc_model": plan.manifest()["pc_model"],
            "matrix_va": plan.manifest()["layout_formula"],
            "vector_va": "vector_base + kb*64",
            "result_va": "used only by PACC_LOAD_BF16/PACC_STORE_BF16",
            "event_counts": dict(event_counts),
            "static_pc_dynamic_counts": dict(pc_counts),
        },
        "patterns": {
            "matrix": matrix_pattern,
            "vector": "one 64B K block per PIM op; scans K then resets when mb advances",
            "result": (
                "not a PIM operand; beta=1 loads it before the K loop and every mb "
                "stores it once after the loop"
            ),
            "pc": (
                "within this rolled kernel, every dynamic (mb,kb) instance executes "
                "the same static PIM instruction site; PC names code, while operands "
                "and loop indices identify data"
            ),
            "prefetch_context": (
                "an instruction may generate matrix and vector translations and, for "
                "row-major weights, several matrix-row subrequests; interpret deltas "
                "per (PC, operand, substream), not from PC alone"
            ),
        },
        "operand_address_deltas": {
            name: _delta_histogram(values) for name, values in operand_addresses.items()
        },
        "pc_operand_segment_deltas": {
            f"{hex(pc)}:{operand}": _delta_histogram(values)
            for (pc, operand), values in sorted(pc_operand_segment_vas.items())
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
                "event_seq": event.event_seq,
                "pim_seq": event.seq if isinstance(event, BoundOperation) else None,
                "event": "PIM_OP" if isinstance(event, BoundOperation) else event.operation,
                "pc_hex": hex(event.pc),
                "asm": event.asm,
                "mb": event.mb,
                "kb": event.kb if isinstance(event, BoundOperation) else None,
                "memory_operands": sorted({fp.operand for fp in event.footprints}),
            }
            for event in events[:examples]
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
    """Write one row per architectural event, footprint, and page intersection."""

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "event_seq",
        "pim_seq",
        "event",
        "operation",
        "pc",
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
        for event in runtime.iter_events():
            is_pim = isinstance(event, BoundOperation)
            event_name = "PIM_OP" if is_pim else "ARCH_REG_OP"
            operation_name = "PIM_GEMV_ACC" if is_pim else event.operation
            for footprint in event.footprints:
                for page in footprint.pages:
                    indices = page["page_table"]
                    writer.writerow(
                        {
                            "event_seq": event.event_seq,
                            "pim_seq": event.seq if is_pim else "",
                            "event": event_name,
                            "operation": operation_name,
                            "pc": hex(event.pc),
                            "mb": event.mb,
                            "kb": event.kb if is_pim else "",
                            "cfg_id": event.cfg_id if is_pim else "",
                            "valid_m": event.valid_rows,
                            "valid_k": event.valid_cols if is_pim else "",
                            "weight_layout": event.weight_layout if is_pim else "",
                            "matrix_row_stride_bytes": (
                                event.matrix_row_stride_bytes if is_pim else ""
                            ),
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


def write_pc_map_csv(runtime: PIMRuntime, path: str | Path) -> Path:
    """Write every dynamic PC with exact W/x/y position and register effect."""

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "event_seq",
        "pim_seq",
        "event",
        "operation",
        "pc",
        "register_effect",
        "mb",
        "kb",
        "nominal_matrix_tile",
        "active_matrix_values",
        "vector_32bf16_block",
        "active_vector_values",
        "logical_output",
        "cfg_id",
        "valid_m",
        "valid_k",
        "weight_layout",
        "matrix_va",
        "vector_va",
        "result_va",
    ]
    hw = runtime.plan.hardware
    problem = runtime.plan.problem
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for event in runtime.iter_events():
            m_start = event.mb * hw.tile_m
            m_stop = min(problem.m, m_start + event.valid_rows)
            if isinstance(event, BoundOperation):
                k_start = event.kb * hw.tile_k
                k_stop = min(problem.k, k_start + event.valid_cols)
                writer.writerow(
                    {
                        "event_seq": event.event_seq,
                        "pim_seq": event.seq,
                        "event": "PIM_OP",
                        "operation": "PIM_GEMV_ACC",
                        "pc": hex(event.pc),
                        "register_effect": "PACC0 <- PACC0 + W_tile*x_tile (32xFP32 commit)",
                        "mb": event.mb,
                        "kb": event.kb,
                        "nominal_matrix_tile": (
                            f"W_tile[{m_start}:{m_start + hw.tile_m},"
                            f"{k_start}:{k_start + hw.tile_k}]"
                        ),
                        "active_matrix_values": f"W[{m_start}:{m_stop},{k_start}:{k_stop}]",
                        "vector_32bf16_block": f"x_pad[{k_start}:{k_start + hw.tile_k}]",
                        "active_vector_values": f"x[{k_start}:{k_stop}]",
                        "logical_output": f"y_partial[{m_start}:{m_stop}] in PACC0",
                        "cfg_id": event.cfg_id,
                        "valid_m": event.valid_rows,
                        "valid_k": event.valid_cols,
                        "weight_layout": event.weight_layout,
                        "matrix_va": hex(event.matrix_va),
                        "vector_va": hex(event.vector_va),
                        "result_va": "",
                    }
                )
            else:
                if event.operation == "PACC_ZERO":
                    effect = "PACC0 <- 0"
                elif event.operation == "PACC_LOAD_BF16":
                    effect = "PACC0 <- BF16_to_FP32(y)"
                else:
                    effect = "y <- FP32_to_BF16(PACC0)"
                writer.writerow(
                    {
                        "event_seq": event.event_seq,
                        "pim_seq": "",
                        "event": "ARCH_REG_OP",
                        "operation": event.operation,
                        "pc": hex(event.pc),
                        "register_effect": effect,
                        "mb": event.mb,
                        "kb": "",
                        "nominal_matrix_tile": "",
                        "active_matrix_values": "",
                        "vector_32bf16_block": "",
                        "active_vector_values": "",
                        "logical_output": f"y[{m_start}:{m_stop}]",
                        "cfg_id": "",
                        "valid_m": event.valid_rows,
                        "valid_k": "",
                        "weight_layout": "",
                        "matrix_va": "",
                        "vector_va": "",
                        "result_va": hex(event.result_va) if event.result_va is not None else "",
                    }
                )
    return output
