"""Compiler policy: lower GEMV to one register-accumulating 32x32 PIM op."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .model import GemvProblem, HardwareContext, TileOrder, WeightLayout


PACC_ZERO_PC = 0x400FF0
PACC_LOAD_PC = 0x400FF8
PIM_GEMV_PC = 0x401000
PACC_STORE_PC = 0x401008
PACC_REGISTER = "PACC0"


@dataclass(frozen=True)
class TileConfig:
    cfg_id: int
    valid_rows: int  # valid M/output rows; tail mask only
    valid_cols: int  # valid K/reduction columns; tail mask only
    layout: str
    matrix_row_stride_bytes: int


@dataclass(frozen=True)
class OpTemplate:
    ordinal: int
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
    def instruction_count(self) -> int:
        """Number of dynamic PIM_GEMV instructions."""

        return len(self.operations)

    @property
    def architectural_instruction_count(self) -> int:
        """PIM ops plus one PACC init and store for every output tile."""

        return self.instruction_count + 2 * self.m_tiles

    @property
    def static_pc(self) -> int:
        """The PIM instruction site in this rolled kernel body.

        The PC identifies code, not a logical tile.  Dynamic ``(mb, kb)``
        instances reuse it because they execute the same loop-body
        instruction.
        """

        return PIM_GEMV_PC

    def validate(self) -> None:
        expected = [(mb, kb) for mb in range(self.m_tiles) for kb in range(self.k_tiles)]
        actual = [(op.mb, op.kb) for op in self.operations]
        if actual != expected:
            raise ValueError("plan must cover every tile exactly once in M-major order")
        if any(op.ordinal != ordinal for ordinal, op in enumerate(self.operations)):
            raise ValueError("PIM operation ordinals must be contiguous")
        for op in self.operations:
            cfg = self.configs[op.cfg_id]
            if not 1 <= cfg.valid_rows <= self.hardware.tile_m:
                raise ValueError("invalid valid_rows")
            if not 1 <= cfg.valid_cols <= self.hardware.tile_k:
                raise ValueError("invalid valid_cols")

    def manifest(self) -> dict:
        hw = self.hardware
        if hw.weight_layout == WeightLayout.PACKED:
            layout_formula = "matrix_tile_va = packed_base + (mb * K_tiles + kb) * 2048"
            tile_inner_formula = (
                "W[mb,kb,row,col] byte offset = "
                "(((mb*K_tiles+kb)*32+row)*32+col)*2"
            )
            placement_contract = (
                "the packed tile contains 32 contiguous 64-byte row segments; "
                "allocator/DRAM mapping supplies the PIM-local placement"
            )
        else:
            lda = ((self.problem.k + hw.tile_k - 1) // hw.tile_k) * hw.tile_k
            layout_formula = (
                "matrix_tile_va = row_major_base + ((mb*32)*lda + kb*32)*2"
            )
            tile_inner_formula = (
                "row p segment = matrix_tile_va + p*lda*2; "
                f"lda={lda} BF16 ({lda * 2} bytes)"
            )
            placement_contract = (
                "a stride-aware PIM-region mapper routes the 32 derived row segments "
                "to the extended AiM datapath"
            )

        init_kind = "PACC_LOAD_BF16" if self.problem.beta == 1.0 else "PACC_ZERO"
        init_pc = PACC_LOAD_PC if self.problem.beta == 1.0 else PACC_ZERO_PC
        return {
            "schema": "PIMPlan-v5",
            "problem": asdict(self.problem),
            "hardware": {
                "tile_m": hw.tile_m,
                "tile_k": hw.tile_k,
                "pacc_registers": hw.pacc_registers,
                "pacc_lanes": hw.pacc_lanes,
                "pacc_dtype": "fp32",
                "pacc_bytes": hw.pacc_bytes,
                "weight_layout": hw.weight_layout.value,
                "layout": hw.layout,
                "lda_elements": self.k_tiles * hw.tile_k
                if hw.weight_layout == WeightLayout.ROW_MAJOR
                else None,
            },
            "tile_order": self.tile_order.value,
            "m_tiles": self.m_tiles,
            "k_tiles": self.k_tiles,
            "instruction_count": self.instruction_count,
            "architectural_instruction_count": self.architectural_instruction_count,
            "pc_model": {
                "source": "synthetic-pseudo-ISA",
                "scope": "one compiled pim.gemv.acc site in the rolled GEMV kernel",
                "pim_pc": PIM_GEMV_PC,
                "pim_pc_hex": hex(PIM_GEMV_PC),
                "dynamic_identity": "(kernel invocation, mb, kb)",
                "pc_identifies_tile": False,
                "mixed_workload_rule": (
                    "reuse a PC only when events execute the same compiled static "
                    "instruction site; distinct static kernel sites require distinct PCs"
                ),
            },
            "static_instructions": [
                {
                    "kind": init_kind,
                    "pc": init_pc,
                    "pc_hex": hex(init_pc),
                    "mnemonic": "pacc.load.bf16" if self.problem.beta else "pacc.zero",
                },
                {
                    "kind": "PIM_GEMV_ACC",
                    "pc": PIM_GEMV_PC,
                    "pc_hex": hex(PIM_GEMV_PC),
                    "mnemonic": "pim.gemv.acc",
                },
                {
                    "kind": "PACC_STORE_BF16",
                    "pc": PACC_STORE_PC,
                    "pc_hex": hex(PACC_STORE_PC),
                    "mnemonic": "pacc.store.bf16",
                },
            ],
            "layout_formula": layout_formula,
            "tile_inner_formula": tile_inner_formula,
            "placement_contract": placement_contract,
            "register_semantics": {
                "architectural_register": PACC_REGISTER,
                "shape": "32 x FP32",
                "pim_instruction": (
                    "PACC0 <- PACC0 + FP32(W_tile(BF16) * x_tile(BF16)); "
                    "the updated 32-lane FP32 value commits after every PIM op"
                ),
                "initialization": (
                    "PACC0 <- 0 for beta=0; PACC0 <- BF16_to_FP32(y_tile) for beta=1"
                ),
                "writeback": "y_tile <- FP32_to_BF16(PACC0) after the K loop",
                "result_va_on_pim_op": False,
            },
            "configs": [asdict(self.configs[key]) for key in sorted(self.configs)],
        }


def compile_plan(
    problem: GemvProblem,
    hardware: HardwareContext | None = None,
    *,
    tile_order: TileOrder = TileOrder.M_MAJOR,
) -> PIMPlan:
    """Lower GEMV in M-major order with one architectural PACC register.

    Every matrix tile in this rolled kernel invocation executes the same static
    PIM instruction site.  PACC0 is initialized before the K loop, read/written
    by every PIM operation, and stored once afterward.
    """

    problem.validate()
    hw = hardware or HardwareContext()
    hw.validate()
    mt = (problem.m + hw.tile_m - 1) // hw.tile_m
    kt = (problem.k + hw.tile_k - 1) // hw.tile_k
    if tile_order != TileOrder.M_MAJOR:
        raise ValueError(f"unsupported tile order: {tile_order}")

    lda_elements = kt * hw.tile_k
    matrix_row_stride_bytes = (
        hw.tile_k * 2
        if hw.weight_layout == WeightLayout.PACKED
        else lda_elements * 2
    )
    config_key_to_id: dict[tuple[int, int], int] = {}
    configs: dict[int, TileConfig] = {}
    operations: list[OpTemplate] = []
    pairs = ((mb, kb) for mb in range(mt) for kb in range(kt))
    for ordinal, (mb, kb) in enumerate(pairs):
        valid_m = min(hw.tile_m, problem.m - mb * hw.tile_m)
        valid_k = min(hw.tile_k, problem.k - kb * hw.tile_k)
        key = (valid_m, valid_k)
        if key not in config_key_to_id:
            cfg_id = len(config_key_to_id)
            config_key_to_id[key] = cfg_id
            configs[cfg_id] = TileConfig(
                cfg_id=cfg_id,
                valid_rows=valid_m,
                valid_cols=valid_k,
                layout=hw.layout,
                matrix_row_stride_bytes=matrix_row_stride_bytes,
            )
        operations.append(OpTemplate(ordinal, mb, kb, config_key_to_id[key]))

    plan = PIMPlan(problem, hw, tile_order, configs, operations)
    plan.validate()
    return plan
