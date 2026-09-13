"""Readable V8 compute slice; not assembled x86 or measured disassembly."""

from pathlib import Path

from .isa import instruction_records, zmm_pair
from .runtime import PIMRuntime


def assembly_text(runtime: PIMRuntime) -> str:
    plan = runtime.plan
    lines = [
        "# Synthetic x86/PIM compute slice. Addresses, masks and config are supplied metadata.",
        "# NOT a full CPU trace: loop branches, GPR updates and mask/config setup are omitted.",
        "# Contract: x[1,M] @ A[M,K] -> y[1,K]; ordinary padded column-major, no packing.",
        "# PIM returns 32 FP32 lanes to two existing ZMMs; one PIM instruction/retirement.",
        "# PIM opcode is proposed, not executable on an unmodified Xeon CPU.",
        f".problem M={plan.problem.m}, K={plan.problem.k}, beta={plan.problem.beta:g}",
        f".layout column-major, LDM={runtime.buffers.matrix.ldm_elements}",
        f".accumulator_pairs {plan.hardware.pacc_registers}; scratch=zmm30",
        "# tail M: read padded 64B and compute valid_m; tail K: no inactive-column reads.",
        "# Loop: K group -> initialize pairs -> for mb -> unrolled K slots -> convert/store.",
        "# Independent output chains permit overlap; actual PIM II/engines remain unspecified.",
        "# Fixed kb, mb+1: matrix/vector +64B. Fixed mb, kb+1: matrix +32*LDM*2; vector unchanged.",
        "# r8=matrix tile base; r9=vector tile base; r10=matrix column stride in bytes.",
    ]
    for s in range(min(plan.hardware.pacc_registers, plan.k_tiles)):
        lines.append(f"# acc{s} -> {':'.join(zmm_pair(s))}; PC={plan.static_pcs[s]:#x}")
    for cfg in plan.configs.values():
        lines.append(f".pimcfg {cfg.cfg_id}, valid_m={cfg.valid_m}, valid_outputs={cfg.valid_outputs}, stride={cfg.matrix_column_stride_bytes}")
    lines.append("\n# Ordered dynamic instructions and ground-truth annotations:")
    for event in instruction_records(runtime):
        pim = event["event"] == "PIM_OP"
        identity = f"E{event['event_seq']:06d}" + (f"/P{event['seq']:06d}" if pim else "")
        annotation = f"group={event['group']} slot={event['slot']} kb={event['kb']}"
        if pim:
            annotation += f" mb={event['mb']} matrix={event['matrix_va']:#x} vector={event['vector_va']:#x}"
        if "mask_value" in event:
            annotation += f" k1={event['mask_value']:#x} (setup omitted)"
        sources = ",".join(f"{d['register']}<-E{d['predecessor_event_seq']}" for d in event["register_dependencies"])
        pages = {(p["va_base"], p["page_size"]) for fp in event["footprints"] for p in fp["pages"]}
        lines.append(f"[{identity}] {event['pc']:#010x}: {event['asm']} # {annotation}; RAW=[{sources}]; unique_pages={len(pages)}")
    return "\n".join(lines) + "\n"


def write_assembly(runtime: PIMRuntime, path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(assembly_text(runtime), encoding="utf-8", newline="\n")
    return output
