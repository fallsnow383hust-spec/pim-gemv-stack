"""Human-readable pseudo assembly for the VA-based PIM macro ISA."""

from __future__ import annotations

from pathlib import Path

from .runtime import PIMRuntime


def _page_summary(operation) -> str:
    pieces: list[str] = []
    for footprint in operation.footprints:
        vpns = ",".join(hex(page["vpn_4k"]) for page in footprint.pages)
        pieces.append(f"{footprint.operand}:{footprint.access}:vpn4k[{vpns}]")
    return " ".join(pieces)


def assembly_text(runtime: PIMRuntime) -> str:
    """Render static ISA semantics plus the dynamic instruction instances."""

    plan = runtime.plan
    hw = plan.hardware
    lines = [
        "# PIM GEMV pseudo assembly; this is not executable x86 machine code.",
        "# Every dynamic line maps one-to-one to a PIM_OP JSONL record by seq.",
        f".problem M={plan.problem.m}, K={plan.problem.k}, beta={plan.problem.beta:g}",
        f".tile rows={hw.tile_m}, cols={hw.tile_k}, weight_bytes={hw.matrix_tile_bytes}",
        f".dtype input=bf16, output=bf16, accumulator=fp32",
        f".layout {hw.layout}",
        f".order {plan.tile_order.value}",
        "",
        "# Tail configurations: valid_rows is M; valid_cols is K.",
    ]
    for cfg_id in sorted(plan.configs):
        cfg = plan.configs[cfg_id]
        lines.append(
            f".pimcfg cfg={cfg.cfg_id}, valid_rows={cfg.valid_rows}, "
            f"valid_cols={cfg.valid_cols}, layout={cfg.layout}"
        )
    lines.extend(
        [
            "",
            "# Static macro instructions used by the M-major lowering:",
        ]
    )
    for item in plan.manifest()["static_instructions"]:
        lines.append(f"# {item['pc_hex']}: {item['mnemonic']} matrix, vector, result, cfg")
    lines.extend(
        [
            "",
            "# Address rules:",
            "# matrix = packed_base + (mb*K_tiles + kb)*2048",
            "# vector = vector_base + kb*64",
            "# result = result_base + mb*64",
            "",
            "# Dynamic instruction stream:",
        ]
    )
    for operation in runtime.iter_operations():
        lines.append(
            f"[{operation.seq:06d}] {operation.pc:#010x}: {operation.asm} "
            f"# mb={operation.mb} kb={operation.kb} "
            f"valid_m={operation.valid_rows} valid_k={operation.valid_cols} "
            f"| {_page_summary(operation)}"
        )
    lines.append("")
    return "\n".join(lines)


def write_assembly(runtime: PIMRuntime, path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(assembly_text(runtime), encoding="utf-8", newline="\n")
    return output
