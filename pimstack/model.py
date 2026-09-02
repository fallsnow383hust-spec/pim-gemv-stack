"""Public data model shared by compiler, runtime, trace, and simulator."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TileOrder(str, Enum):
    """Architectural order of logical 32x32 GEMV tiles.

    The artifact intentionally exposes one conservative order.  Alternative
    stationary dataflows require explicit buffer residency and spill models;
    a loop interchange alone is not a hardware dataflow.
    """

    M_MAJOR = "m-major"


class WeightLayout(str, Enum):
    """Software-visible organization of the logical ``W[M,K]`` buffer."""

    PACKED = "packed"
    ROW_MAJOR = "row-major"

    @property
    def layout_id(self) -> str:
        return {
            WeightLayout.PACKED: "PIM_TILE_M32K32_ROW_INNER_V1",
            WeightLayout.ROW_MAJOR: "PIM_ROW_MAJOR_LDA32_V1",
        }[self]


class Phase(str, Enum):
    """Architectural accumulator stage of one 32x32 macro instruction."""

    INIT = "INIT"
    ACC = "ACC"
    FINAL = "FINAL"
    SINGLE = "SINGLE"

    @property
    def initializes_accumulator(self) -> bool:
        return self in (Phase.INIT, Phase.SINGLE)

    @property
    def writes_result(self) -> bool:
        return self in (Phase.FINAL, Phase.SINGLE)


class PagePolicy(str, Enum):
    BASE_4K = "4k"
    HUGE_2M = "2m"
    GIGA_1G = "1g"
    MIXED = "mixed"


class AddressMode(str, Enum):
    """Which address appears as the architectural operand in the trace.

    HOST preserves the actual NumPy backing pointer and is suitable for 4 KiB
    traces.  REPLAY preserves real allocation sizes/offsets but rebases buffers
    into controlled, page-aligned regions so 2 MiB/1 GiB policies can be
    compared without requiring privileged huge-page allocation on the host.
    Every trace retains both addresses.
    """

    HOST = "host"
    REPLAY = "replay"


@dataclass(frozen=True)
class GemvProblem:
    m: int
    k: int
    alpha: float = 1.0
    beta: float = 0.0

    def validate(self) -> None:
        if self.m <= 0 or self.k <= 0:
            raise ValueError("M and K must be positive")
        if self.alpha != 1.0:
            raise ValueError("PIM fast path currently requires alpha=1")
        if self.beta not in (0.0, 1.0):
            raise ValueError("PIM fast path currently requires beta=0 or beta=1")


@dataclass(frozen=True)
class HardwareContext:
    tile_m: int = 32
    tile_k: int = 32
    accumulator_slots: int = 1
    weight_layout: WeightLayout = WeightLayout.PACKED

    def validate(self) -> None:
        if self.tile_m != 32 or self.tile_k != 32:
            raise ValueError("This artifact implements the fixed 32x32 ISA tile")
        if self.accumulator_slots < 1:
            raise ValueError("at least one output-tile accumulator is required")

    @property
    def layout(self) -> str:
        return self.weight_layout.layout_id

    @property
    def matrix_tile_bytes(self) -> int:
        return self.tile_m * self.tile_k * 2

    @property
    def vector_tile_bytes(self) -> int:
        return self.tile_k * 2

    @property
    def result_tile_bytes(self) -> int:
        return self.tile_m * 2
