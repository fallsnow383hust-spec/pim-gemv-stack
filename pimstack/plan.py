"""Compiler policy for register-blocked column-major vector-matrix multiply."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .model import GemvProblem, HardwareContext, TileOrder


PACC_ZERO_PC_BASE = 0x400F00
PACC_LOAD_PC_BASE = 0x400F40
PIM_VMM_PC_BASE = 0x401000
PACC_STORE_PC_BASE = 0x401100
PC_STRIDE = 0x8


def pacc_register(slot: int) -> str:
    return f"PACC{slot}"


def pacc_zero_pc(slot: int) -> int:
    return PACC_ZERO_PC_BASE + slot * PC_STRIDE


def pacc_load_pc(slot: int) -> int:
    return PACC_LOAD_PC_BASE + slot * PC_STRIDE


def pim_vmm_pc(slot: int) -> int:
    return PIM_VMM_PC_BASE + slot * PC_STRIDE


def pacc_store_pc(slot: int) -> int:
    return PACC_STORE_PC_BASE + slot * PC_STRIDE


@dataclass(frozen=True)
class TileConfig:
    cfg_id: int
    valid_m: int  # valid reduction rows from the 1xM input vector
    valid_outputs: int  # valid K/output columns, PUs, and PACC lanes
    layout: str
    matrix_column_stride_bytes: int


@dataclass(frozen=True)
class OpTemplate:
    ordinal: int
    group: int
    slot: int
    mb: int
    kb: int
    cfg_id: int


@dataclass
class PIMPlan:
    problem: GemvProblem
    hardware: HardwareContext
    tile_order: TileOrder
    configs: dict[int, TileConfig] = field(default_factory=dict)
    operations: list[OpTemplate] = field(default_factory=list)

    @property
    def m_tiles(self) -> int:
        return (self.problem.m + self.hardware.tile_m - 1) // self.hardware.tile_m

    @property
    def k_tiles(self) -> int:
        return (self.problem.k + self.hardware.tile_k - 1) // self.hardware.tile_k

    @property
    def k_groups(self) -> int:
        r = self.hardware.pacc_registers
        return (self.k_tiles + r - 1) // r

    @property
    def instruction_count(self) -> int:
        return len(self.operations)

    @property
    def architectural_instruction_count(self) -> int:
        # Compute slice only: 2 zeros (or 4 BF16 expansion instructions),
        # one final FP32->BF16 conversion and one store per output tile.
        return self.instruction_count + (6 if self.problem.beta else 4) * self.k_tiles

    @property
    def logical_event_count(self) -> int:
        return self.instruction_count + 2 * self.k_tiles

    @property
    def static_pcs(self) -> tuple[int, ...]:
        used = min(self.hardware.pacc_registers, self.k_tiles)
        return tuple(pim_vmm_pc(slot) for slot in range(used))

    @property
    def static_pc(self) -> int:
        """Compatibility accessor for the first unrolled PIM instruction site."""

        return self.static_pcs[0]

    def group_kbs(self, group: int) -> tuple[int, ...]:
        start = group * self.hardware.pacc_registers
        stop = min(self.k_tiles, start + self.hardware.pacc_registers)
        return tuple(range(start, stop))

    def validate(self) -> None:
        if self.tile_order != TileOrder.K_BLOCKED_M_MAJOR:
            raise ValueError("unsupported tile order")
        expected = [
            (group, slot, mb, kb)
            for group in range(self.k_groups)
            for mb in range(self.m_tiles)
            for slot, kb in enumerate(self.group_kbs(group))
        ]
        actual = [(op.group, op.slot, op.mb, op.kb) for op in self.operations]
        if actual != expected:
            raise ValueError("plan must use K-register-blocked, M-major order")
        if any(op.ordinal != ordinal for ordinal, op in enumerate(self.operations)):
            raise ValueError("PIM operation ordinals must be contiguous")
        for op in self.operations:
            cfg = self.configs[op.cfg_id]
            if not 1 <= cfg.valid_m <= self.hardware.tile_m:
                raise ValueError("invalid valid_m")
            if not 1 <= cfg.valid_outputs <= self.hardware.tile_k:
                raise ValueError("invalid valid_outputs")

    def _logical_manifest(self) -> dict:
        hw = self.hardware
        ldm = self.m_tiles * hw.tile_m
        init_kind = "PACC_LOAD_BF16" if self.problem.beta == 1.0 else "PACC_ZERO"
        used = min(hw.pacc_registers, self.k_tiles)
        static_instructions: list[dict] = []
        for slot in range(used):
            init_pc = pacc_load_pc(slot) if self.problem.beta else pacc_zero_pc(slot)
            static_instructions.extend(
                [
                    {
                        "kind": init_kind,
                        "slot": slot,
                        "pc": init_pc,
                        "pc_hex": hex(init_pc),
                        "mnemonic": (
                            f"pacc.load.bf16 {pacc_register(slot)}"
                            if self.problem.beta
                            else f"pacc.zero {pacc_register(slot)}"
                        ),
                    },
                    {
                        "kind": "PIM_VMM_ACC",
                        "slot": slot,
                        "pc": pim_vmm_pc(slot),
                        "pc_hex": hex(pim_vmm_pc(slot)),
                        "mnemonic": f"pim.vmm.acc {pacc_register(slot)}",
                    },
                    {
                        "kind": "PACC_STORE_BF16",
                        "slot": slot,
                        "pc": pacc_store_pc(slot),
                        "pc_hex": hex(pacc_store_pc(slot)),
                        "mnemonic": f"pacc.store.bf16 {pacc_register(slot)}",
                    },
                ]
            )
        return {
            "schema": "PIMPlan-v7",
            "operation": "y[1,K] = x[1,M] @ A[M,K]",
            "problem": asdict(self.problem),
            "dimension_meaning": {
                "M": "input-vector length and reduction dimension",
                "K": "output-vector length and matrix-column dimension",
            },
            "hardware": {
                "tile_m": hw.tile_m,
                "tile_k": hw.tile_k,
                "pus": hw.tile_k,
                "pu_ownership": "PU j owns matrix tile column j and output lane j",
                "pacc_registers": hw.pacc_registers,
                "pacc_lanes": hw.pacc_lanes,
                "pacc_dtype": "fp32",
                "pacc_bytes_each": hw.pacc_bytes,
                "matrix_layout": hw.matrix_layout.value,
                "layout": hw.layout,
                "ldm_elements": ldm,
            },
            "tile_order": self.tile_order.value,
            "loop_order": "for each K register block: init; for mb; for unrolled K slot; store",
            "m_tiles": self.m_tiles,
            "k_tiles": self.k_tiles,
            "k_groups": self.k_groups,
            "instruction_count": self.instruction_count,
            "architectural_instruction_count": self.architectural_instruction_count,
            "pc_model": {
                "source": "synthetic-pseudo-ISA",
                "scope": "one static PIM site per unrolled PACC slot",
                "pim_pcs": list(self.static_pcs),
                "pim_pc_hex": [hex(pc) for pc in self.static_pcs],
                "dynamic_identity": "(kernel invocation, group, mb, kb, slot)",
                "pc_identifies_tile": False,
                "pc_identifies_unrolled_slot": True,
            },
            "static_instructions": static_instructions,
            "layout_formula": (
                "matrix_tile_va = column_major_base + "
                "((kb*32)*ldm + mb*32)*2"
            ),
            "tile_inner_formula": (
                "PU j column = matrix_tile_va + j*ldm*2; "
                f"ldm={ldm} BF16 ({ldm * 2} bytes); transfer=64B"
            ),
            "placement_contract": (
                "VA column-major layout exposes one contiguous 64B column per PU; "
                "VA-to-PA and PA-to-DRAM placement remain separate mechanisms"
            ),
            "register_semantics": {
                "architectural_registers": [pacc_register(i) for i in range(used)],
                "shape_each": "32 x FP32",
                "pim_instruction": (
                    "PACCslot[j] <- PACCslot[j] + "
                    "sum_i BF16(x[i]) * BF16(A[i,j]); every PIM op commits "
                    "the updated 32-lane FP32 architectural register"
                ),
                "true_dependency": (
                    "same slot/K output tile across successive mb values is a RAW chain"
                ),
                "independence": (
                    "different slots/K output tiles in the same mb have no register data dependency"
                ),
                "store_dependency": (
                    "each PACC store has a true RAW dependency on the final PIM update "
                    "of the same slot"
                ),
                "ooo_scope": (
                    "OoO scheduling may overlap independent PACC chains and translation/queueing; "
                    "it cannot rename away a same-chain reduction RAW. PIM compute overlap is "
                    "bounded separately by the number and pipelining of PIM execution resources."
                ),
                "initialization": (
                    "PACCslot <- 0 for beta=0; load matching y tile for beta=1"
                ),
                "writeback": (
                    "matching y tile <- BF16(PACCslot) once after all M tiles"
                ),
                "result_va_on_pim_op": False,
            },
            "configs": [asdict(self.configs[key]) for key in sorted(self.configs)],
        }

    def manifest(self) -> dict:
        """Public V8 contract; legacy PACC objects are internal compiler IR."""
        from .isa import SCRATCH_ZMM, zmm_pair

        result = self._logical_manifest()
        used = min(self.hardware.pacc_registers, self.k_tiles)
        pairs = [list(zmm_pair(s)) for s in range(used)]
        result["schema"] = "PIMPlan-v8"
        result["trace_scope"] = "compute slice; excludes branches, GPR address generation and mask/config setup"
        result["logical_event_count"] = self.logical_event_count
        result["compute_slice_instruction_count"] = self.architectural_instruction_count
        result["architectural_instruction_count_note"] = "alias for compute_slice_instruction_count, NOT full CPU instruction count"
        for key in ("pacc_registers", "pacc_lanes", "pacc_dtype", "pacc_bytes_each"):
            result["hardware"].pop(key, None)
        result["hardware"].update(accumulator_pairs=self.hardware.pacc_registers,
                                  zmm_registers_used=2 * used, scratch_zmm=SCRATCH_ZMM,
                                  additional_accumulator_architectural_state_bytes=0)
        result["static_instructions"] = [
            {"kind": "PIM_VMM_ACC", "slot": s, "pc": pim_vmm_pc(s),
             "pc_hex": hex(pim_vmm_pc(s)), "destination_registers": list(zmm_pair(s)),
             "mnemonic": f"pim.vmm.acc {':'.join(zmm_pair(s))}, r8, r9, r10, cfg"}
            for s in range(used)
        ]
        result["pc_model"]["scope"] = "one static PIM site per unrolled ZMM accumulator pair"
        result["register_semantics"] = {
            "logical_accumulator_type": "32 x FP32; compiler IR only",
            "architectural_register_pairs": pairs, "scratch_register": SCRATCH_ZMM,
            "lanes_per_zmm": 16, "bytes_per_zmm": 64,
            "bytes_per_pair": 128, "additional_accumulator_architectural_state_bytes": 0,
            "pim_sources_and_destinations": "the same two ZMM names; rename tracks two independent physical destinations",
            "retirement": "one PIM instruction, two destinations, one architectural retirement",
            "true_dependency": "same output block across successive M tiles is a two-register RAW chain",
            "initialization": "two VXORPS; beta=1 uses two VPMOVZXWD/VPSLLD sequences",
            "writeback": "VCVTNE2PS2BF16 zmm30, high, low then masked VMOVDQU16",
            "result_va_on_pim_op": False,
            "compute_concurrency": "independent pairs expose ILP; PIM throughput is unspecified",
            "accumulation_contract": "FP32 tile dot followed by FP32 addition; no claim about physical AiM reduction order",
        }
        result["tail_memory_contract"] = {
            "m": "64B padded column/vector transfer; arithmetic uses valid_m lanes",
            "k": "invalid output columns generate no matrix access; final store writes only valid outputs",
        }
        result["configuration_contract"] = {
            "status": "explicit decoded operands for trace replay; binary encoding not frozen",
            "stride": "r10 carries column stride in bytes",
            "masks": "per-event values supplied externally in this compute slice",
            "new_config_state": "not claimed absent; persistent TILECFG, if chosen later, needs an explicit context-switch contract",
        }
        return result


def compile_plan(
    problem: GemvProblem,
    hardware: HardwareContext | None = None,
    *,
    tile_order: TileOrder = TileOrder.K_BLOCKED_M_MAJOR,
) -> PIMPlan:
    """Lower ``x[1,M] @ A[M,K]`` using a finite PACC register block."""

    problem.validate()
    hw = hardware or HardwareContext()
    hw.validate()
    if tile_order != TileOrder.K_BLOCKED_M_MAJOR:
        raise ValueError(f"unsupported tile order: {tile_order}")

    mt = (problem.m + hw.tile_m - 1) // hw.tile_m
    kt = (problem.k + hw.tile_k - 1) // hw.tile_k
    ldm_elements = mt * hw.tile_m
    column_stride_bytes = ldm_elements * 2
    config_key_to_id: dict[tuple[int, int], int] = {}
    configs: dict[int, TileConfig] = {}
    operations: list[OpTemplate] = []
    ordinal = 0
    groups = (kt + hw.pacc_registers - 1) // hw.pacc_registers
    for group in range(groups):
        first_kb = group * hw.pacc_registers
        group_kbs = range(first_kb, min(kt, first_kb + hw.pacc_registers))
        for mb in range(mt):
            valid_m = min(hw.tile_m, problem.m - mb * hw.tile_m)
            for slot, kb in enumerate(group_kbs):
                valid_outputs = min(hw.tile_k, problem.k - kb * hw.tile_k)
                key = (valid_m, valid_outputs)
                if key not in config_key_to_id:
                    cfg_id = len(config_key_to_id)
                    config_key_to_id[key] = cfg_id
                    configs[cfg_id] = TileConfig(
                        cfg_id=cfg_id,
                        valid_m=valid_m,
                        valid_outputs=valid_outputs,
                        layout=hw.layout,
                        matrix_column_stride_bytes=column_stride_bytes,
                    )
                operations.append(
                    OpTemplate(
                        ordinal,
                        group,
                        slot,
                        mb,
                        kb,
                        config_key_to_id[key],
                    )
                )
                ordinal += 1

    plan = PIMPlan(problem, hw, tile_order, configs, operations)
    plan.validate()
    return plan
