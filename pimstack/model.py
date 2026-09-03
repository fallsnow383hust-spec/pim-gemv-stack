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
    """Software-visible organization of the logical ``W[M,K]`` buffer.

    The artifact intentionally exposes only ordinary row-major storage.  The
    leading dimension is padded to a multiple of 32 BF16 values so every
    fixed-width K block is safe to access, but matrix elements are not tiled
    or reordered.
    """

    ROW_MAJOR = "row-major"

    @property
    def layout_id(self) -> str:
        return "PIM_ROW_MAJOR_LDA32_V1"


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
    pacc_registers: int = 1
    weight_layout: WeightLayout = WeightLayout.ROW_MAJOR

    def validate(self) -> None:
        if self.tile_m != 32 or self.tile_k != 32:
            raise ValueError("This artifact implements the fixed 32x32 ISA tile")
        if self.pacc_registers < 1:
            raise ValueError("at least one architectural PACC register is required")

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

    @property
    def pacc_lanes(self) -> int:
        return self.tile_m

    @property
    def pacc_bytes(self) -> int:
        return self.pacc_lanes * 4
