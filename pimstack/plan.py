"""Compiler policy: lower one GEMV into fixed 32x32 PIM operations."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .model import GemvProblem, HardwareContext, Phase, TileOrder, WeightLayout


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
    phase: Phase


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
        return len(self.operations)

    def pc_for_phase(self, phase: Phase) -> int:
        return {
            Phase.INIT: 0x401000,
            Phase.ACC: 0x401008,
            Phase.FINAL: 0x401010,
            Phase.SINGLE: 0x401018,
        }[phase]

    @property
    def static_pc(self) -> int:
        """Compatibility alias for the first static PIM instruction PC."""

        return self.pc_for_phase(Phase.INIT)

    def validate(self) -> None:
        expected = {(mb, kb) for mb in range(self.m_tiles) for kb in range(self.k_tiles)}
        actual = [(op.mb, op.kb) for op in self.operations]
        if len(actual) != len(expected) or set(actual) != expected:
            raise ValueError("plan must cover every logical tile exactly once")
        for op in self.operations:
            cfg = self.configs[op.cfg_id]
            if not 1 <= cfg.valid_rows <= self.hardware.tile_m:
                raise ValueError("invalid valid_rows")
            if not 1 <= cfg.valid_cols <= self.hardware.tile_k:
                raise ValueError("invalid valid_cols")
            if op.phase.initializes_accumulator != (op.kb == 0):
                raise ValueError("INIT phase does not match K tile")
            if op.phase.writes_result != (op.kb == self.k_tiles - 1):
                raise ValueError("FINAL phase does not match K tile")

    def manifest(self) -> dict:
        hw = self.hardware
        if hw.weight_layout == WeightLayout.PACKED:
            layout_formula = "matrix_tile_va = packed_base + (mb * K_tiles + kb) * 2048"
            tile_inner_formula = (
                "W[mb,kb,row,col] byte offset = "
                "(((mb*K_tiles+kb)*32+row)*32+col)*2"
            )
            pu_mapping = (
                "PU p reads tile_base+p*64 and computes framework output row mb*32+p; "
                "this row is column p in the transposed ISA tile view A=W_tile^T"
            )
        else:
            lda = ((self.problem.k + hw.tile_k - 1) // hw.tile_k) * hw.tile_k
            layout_formula = (
                "matrix_tile_va = row_major_base + "
                "((mb*32)*lda + kb*32)*2"
            )
            tile_inner_formula = (
                "PU p row segment = matrix_tile_va + p*lda*2; "
                f"lda={lda} BF16 ({lda * 2} bytes)"
            )
            pu_mapping = (
                "PU p reads framework row base+p*lda_bytes (column p of ISA view "
                "A=W_tile^T); a stride-aware PIM-region mapper must route the 32 "
                "derived lanes to the 32 parallel PUs"
            )
        return {
            "schema": "PIMPlan-v4",
            "problem": asdict(self.problem),
            "hardware": {
                "tile_m": hw.tile_m,
                "tile_k": hw.tile_k,
                "accumulator_slots": hw.accumulator_slots,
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
            "static_instructions": [
                {
                    "phase": phase.value,
                    "pc": self.pc_for_phase(phase),
                    "pc_hex": hex(self.pc_for_phase(phase)),
                    "mnemonic": f"pim.gemv.{phase.value.lower()}",
                }
                for phase in Phase
            ],
            "layout_formula": layout_formula,
            "tile_inner_formula": tile_inner_formula,
            "pu_mapping_contract": pu_mapping,
            "phase_semantics": {
                "INIT": "initialize FP32 accumulator, then accumulate this tile",
                "ACC": "accumulate this tile into the live FP32 accumulator",
                "FINAL": "accumulate this tile, convert to BF16, and write result",
                "SINGLE": "INIT and FINAL in one instruction",
            },
            "configs": [asdict(self.configs[key]) for key in sorted(self.configs)],
        }


def _phase(kb: int, k_tiles: int) -> Phase:
    if k_tiles == 1:
        return Phase.SINGLE
    if kb == 0:
        return Phase.INIT
    if kb == k_tiles - 1:
        return Phase.FINAL
    return Phase.ACC


def compile_plan(
    problem: GemvProblem,
    hardware: HardwareContext | None = None,
    *,
    tile_order: TileOrder = TileOrder.M_MAJOR,
) -> PIMPlan:
    """Lower GEMV in a conservative M-major order.

    One 32-element FP32 output accumulator remains live while all K tiles for
    that output tile execute.  This is a concrete lowering order, not a claim
    that the backend implements a general "output-stationary" dataflow.
    """

    problem.validate()
    hw = hardware or HardwareContext()
    hw.validate()
    mt = (problem.m + hw.tile_m - 1) // hw.tile_m
    kt = (problem.k + hw.tile_k - 1) // hw.tile_k
    if tile_order != TileOrder.M_MAJOR:
        raise ValueError(f"unsupported tile order: {tile_order}")
    pairs = [(mb, kb) for mb in range(mt) for kb in range(kt)]
    lda_elements = kt * hw.tile_k
    matrix_row_stride_bytes = (
        hw.tile_k * 2
        if hw.weight_layout == WeightLayout.PACKED
        else lda_elements * 2
    )

    config_key_to_id: dict[tuple[int, int], int] = {}
    configs: dict[int, TileConfig] = {}
    operations: list[OpTemplate] = []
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
        operations.append(
            OpTemplate(
                ordinal=ordinal,
                mb=mb,
                kb=kb,
                cfg_id=config_key_to_id[key],
                phase=_phase(kb, kt),
            )
        )

    plan = PIMPlan(
        problem=problem,
        hardware=hw,
        tile_order=tile_order,
        configs=configs,
        operations=operations,
    )
    plan.validate()
    return plan
