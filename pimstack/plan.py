"""Compiler policy: lower one GEMV into fixed 32x32 PIM operations."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .model import GemvProblem, HardwareContext, Phase, Schedule


@dataclass(frozen=True)
class TileConfig:
    cfg_id: int
    valid_rows: int  # logical K rows in A[K,M]
    valid_cols: int  # logical M/output columns in A[K,M]
    layout: str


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
    schedule: Schedule
    bos_group: int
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

    @property
    def static_pc(self) -> int:
        return {
            Schedule.ACTIVATION_STATIONARY: 0x401000,
            Schedule.OUTPUT_STATIONARY: 0x402000,
            Schedule.BOUNDED_OUTPUT_STATIONARY: 0x403000,
        }[self.schedule]

    def validate(self) -> None:
        expected = {(mb, kb) for mb in range(self.m_tiles) for kb in range(self.k_tiles)}
        actual = [(op.mb, op.kb) for op in self.operations]
        if len(actual) != len(expected) or set(actual) != expected:
            raise ValueError("plan must cover every logical tile exactly once")
        for op in self.operations:
            cfg = self.configs[op.cfg_id]
            if not 1 <= cfg.valid_rows <= self.hardware.tile_k:
                raise ValueError("invalid valid_rows")
            if not 1 <= cfg.valid_cols <= self.hardware.tile_m:
                raise ValueError("invalid valid_cols")
            if op.phase.first_k != (op.kb == 0):
                raise ValueError("first_k phase does not match K tile")
            if op.phase.last_k != (op.kb == self.k_tiles - 1):
                raise ValueError("last_k phase does not match K tile")

    def manifest(self) -> dict:
        return {
            "schema": "PIMPlan-v1",
            "problem": asdict(self.problem),
            "hardware": asdict(self.hardware),
            "schedule": self.schedule.value,
            "bos_group": self.bos_group,
            "m_tiles": self.m_tiles,
            "k_tiles": self.k_tiles,
            "instruction_count": self.instruction_count,
            "static_pc": self.static_pc,
            "configs": [asdict(self.configs[key]) for key in sorted(self.configs)],
        }


def _phase(kb: int, k_tiles: int) -> Phase:
    if k_tiles == 1:
        return Phase.SINGLE
    if kb == 0:
        return Phase.FIRST
    if kb == k_tiles - 1:
        return Phase.LAST
    return Phase.ACC


def compile_plan(
    problem: GemvProblem,
    hardware: HardwareContext | None = None,
    *,
    schedule: Schedule = Schedule.BOUNDED_OUTPUT_STATIONARY,
    bos_group: int | None = None,
) -> PIMPlan:
    """Create schedule/layout metadata without consulting TLB or page size."""

    problem.validate()
    hw = hardware or HardwareContext()
    hw.validate()
    mt = (problem.m + hw.tile_m - 1) // hw.tile_m
    kt = (problem.k + hw.tile_k - 1) // hw.tile_k
    group = bos_group if bos_group is not None else hw.accumulator_slots
    if group <= 0:
        raise ValueError("bos_group must be positive")

    pairs: list[tuple[int, int]] = []
    if schedule == Schedule.OUTPUT_STATIONARY:
        pairs = [(mb, kb) for mb in range(mt) for kb in range(kt)]
    elif schedule == Schedule.ACTIVATION_STATIONARY:
        pairs = [(mb, kb) for kb in range(kt) for mb in range(mt)]
    elif schedule == Schedule.BOUNDED_OUTPUT_STATIONARY:
        for mb0 in range(0, mt, group):
            for kb in range(kt):
                for mb in range(mb0, min(mt, mb0 + group)):
                    pairs.append((mb, kb))
    else:
        raise ValueError(f"unsupported schedule: {schedule}")

    config_key_to_id: dict[tuple[int, int], int] = {}
    configs: dict[int, TileConfig] = {}
    operations: list[OpTemplate] = []
    for ordinal, (mb, kb) in enumerate(pairs):
        valid_m = min(hw.tile_m, problem.m - mb * hw.tile_m)
        valid_k = min(hw.tile_k, problem.k - kb * hw.tile_k)
        key = (valid_k, valid_m)
        if key not in config_key_to_id:
            cfg_id = len(config_key_to_id)
            config_key_to_id[key] = cfg_id
            configs[cfg_id] = TileConfig(
                cfg_id=cfg_id,
                valid_rows=valid_k,
                valid_cols=valid_m,
                layout=hw.layout,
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
        schedule=schedule,
        bos_group=group,
        configs=configs,
        operations=operations,
    )
    plan.validate()
    return plan
