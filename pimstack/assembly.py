"""Human-readable pseudo assembly for the architectural-PACC PIM ISA."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .model import WeightLayout
from .runtime import BoundArchitecturalOperation, BoundOperation, PIMRuntime


def _page_summary(event) -> str:
    grouped: dict[tuple[str, str], dict] = defaultdict(
        lambda: {"segments": 0, "vpns": set()}
    )
    for footprint in event.footprints:
        item = grouped[(footprint.operand, footprint.access)]
        item["segments"] += 1
        item["vpns"].update(int(page["vpn_4k"]) for page in footprint.pages)
    pieces: list[str] = []
    for (operand, access), item in grouped.items():
        ordered = sorted(item["vpns"])
        shown = ",".join(hex(vpn) for vpn in ordered[:8])
        omitted = f",+{len(ordered) - 8}" if len(ordered) > 8 else ""
        pieces.append(
            f"{operand}:{access}:segments={item['segments']}:vpn4k[{shown}{omitted}]"
        )
    return " ".join(pieces) if pieces else "no-memory"


def assembly_text(runtime: PIMRuntime) -> str:
    """Render static lowering and the complete dynamic architectural sequence."""

    plan = runtime.plan
    hw = plan.hardware
    if hw.weight_layout == WeightLayout.PACKED:
        matrix_rule = "# matrix = packed_base + (mb*K_tiles + kb)*2048"
        footprint_rule = "# matrix footprint = one contiguous valid_rows*64B region"
    else:
        lda = runtime.buffers.weights.lda_elements
        matrix_rule = (
            "# matrix = row_major_base + ((mb*32)*lda + kb*32)*2; "
            f"lda={lda} BF16"
        )
        footprint_rule = "# matrix footprint = valid_rows 64B segments at lda*2 stride"

    init_asm = (
        "pacc.load.bf16 PACC0, y[mb]"
        if plan.problem.beta == 1.0
        else "pacc.zero PACC0"
    )
    lines = [
        "# PIM GEMV architectural pseudo assembly; not executable x86 machine code.",
        "# PACC0 is an architectural 32xFP32 (128-byte) register.",
        "# Every PIM op reads PACC0 and commits the updated FP32 value to PACC0.",
        "# This rolled kernel has one static PIM instruction site.",
        "# Its dynamic (mb,kb) instances reuse the PC; PC identifies code, not a tile.",
        "# In mixed traces, only executions of the same compiled site may share this PC.",
        f".problem M={plan.problem.m}, K={plan.problem.k}, beta={plan.problem.beta:g}",
        f".tile rows={hw.tile_m}, cols={hw.tile_k}, weight_bytes={hw.matrix_tile_bytes}",
        ".dtype matrix=bf16, vector=bf16, pacc=fp32, result=bf16",
        f".pacc registers={hw.pacc_registers}, lanes={hw.pacc_lanes}, bytes={hw.pacc_bytes}",
        f".layout {hw.layout}",
        f".order {plan.tile_order.value}",
        "",
        "# Tail configurations: valid_rows/valid_cols mask a fixed 32x32 operation.",
    ]
    for cfg_id in sorted(plan.configs):
        cfg = plan.configs[cfg_id]
        lines.append(
            f".pimcfg cfg={cfg.cfg_id}, valid_rows={cfg.valid_rows}, "
            f"valid_cols={cfg.valid_cols}, layout={cfg.layout}, "
            f"matrix_row_stride_bytes={cfg.matrix_row_stride_bytes}"
        )
    lines.extend(
        [
            "",
            "# Static instruction sites used by this lowering:",
        ]
    )
    for item in plan.manifest()["static_instructions"]:
        lines.append(f"# {item['pc_hex']}: {item['mnemonic']}")
    lines.extend(
        [
            "",
            "# Static loop skeleton:",
            f"# for mb in 0..{plan.m_tiles - 1}:",
            f"#   {init_asm}",
            f"#   for kb in 0..{plan.k_tiles - 1}:",
            "#     pim.gemv.acc PACC0, matrix[mb,kb], x[kb], cfg",
            "#     # architectural commit: PACC0 <- PACC0 + W_tile*x_tile",
            "#   pacc.store.bf16 y[mb], PACC0",
            "#",
            "# Within one mb: W and x advance in K while y waits for the final store.",
            "# When mb advances: x resets, W moves to the next M tile, and y advances.",
            "",
            "# Logical operand positions for PIM instance (mb,kb):",
            "#   x32      = x_pad[kb*32 : kb*32+32]",
            "#   W tile   = W[mb*32:mb*32+32, kb*32:kb*32+32]",
            "#   active x/W are clipped by K/M and valid_cols/valid_rows",
            "#   y is not a PIM operand; it is accessed only by PACC load/store",
            "",
            "# Address rules:",
            matrix_rule,
            footprint_rule,
            "# vector = vector_base + kb*64",
            "# result = result_base + mb*64, used only by pacc.load/store",
            "",
            "# Dynamic architectural instruction stream:",
        ]
    )
    for event in runtime.iter_events():
        m_start = event.mb * hw.tile_m
        m_stop = min(plan.problem.m, m_start + event.valid_rows)
        if isinstance(event, BoundOperation):
            k_start = event.kb * hw.tile_k
            k_stop = min(plan.problem.k, k_start + event.valid_cols)
            nominal_m_stop = m_start + hw.tile_m
            nominal_k_stop = k_start + hw.tile_k
            lines.append(
                f"[E{event.event_seq:06d}/P{event.seq:06d}] {event.pc:#010x}: "
                f"{event.asm} # mb={event.mb} kb={event.kb} "
                f"tile=({event.mb},{event.kb}) "
                f"nominal_W[{m_start}:{nominal_m_stop},{k_start}:{nominal_k_stop}] "
                f"active_W[{m_start}:{m_stop},{k_start}:{k_stop}] "
                f"x32[{k_start}:{nominal_k_stop}] active_x[{k_start}:{k_stop}] "
                f"PACC0=y_partial[{m_start}:{m_stop}] "
                f"| {_page_summary(event)}"
            )
        else:
            y_position = f"y[{m_start}:{m_stop}]"
            lines.append(
                f"[E{event.event_seq:06d}] {event.pc:#010x}: {event.asm} "
                f"# mb={event.mb} {y_position} | {_page_summary(event)}"
            )
    lines.append("")
    return "\n".join(lines)


def write_assembly(runtime: PIMRuntime, path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(assembly_text(runtime), encoding="utf-8", newline="\n")
    return output
