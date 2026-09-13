"""Public data model shared by compiler, runtime, trace, and simulator."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TileOrder(str, Enum):
    """Validated register-blocked order for ``x[1,M] @ A[M,K]``.

    A finite group of K/output tiles is kept in architectural PACC registers.
    Inside that group, M/reduction tiles are visited in order and the K slots
    are the independent, unrolled inner instructions.
    """

    K_BLOCKED_M_MAJOR = "k-blocked-m-major"


class MatrixLayout(str, Enum):
    """Software-visible VA organization of the logical ``A[M,K]`` matrix."""

    COLUMN_MAJOR = "column-major"

    @property
    def layout_id(self) -> str:
        return "PIM_COLUMN_MAJOR_LDM32_V1"


class PagePolicy(str, Enum):
    BASE_4K = "4k"
    HUGE_2M = "2m"
    GIGA_1G = "1g"
    MIXED = "mixed"


class AddressMode(str, Enum):
    """Which address appears as the architectural operand in the trace."""

    HOST = "host"
    REPLAY = "replay"


@dataclass(frozen=True)
class GemvProblem:
    """Vector-matrix multiply ``y[1,K] = x[1,M] @ A[M,K]``."""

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
    tile_m: int = 32  # reduction rows consumed by one instruction
    tile_k: int = 32  # output columns / PUs / PACC lanes
    pacc_registers: int = 4  # compatibility name: logical blocks, each maps to two ZMMs
    matrix_layout: MatrixLayout = MatrixLayout.COLUMN_MAJOR

    def validate(self) -> None:
        if self.tile_m != 32 or self.tile_k != 32:
            raise ValueError("This artifact implements the fixed 32x32 ISA tile")
        if not 1 <= self.pacc_registers <= 15:
            raise ValueError("use 1..15 accumulator pairs; zmm30 is reserved for BF16 conversion")

    @property
    def layout(self) -> str:
        return self.matrix_layout.layout_id

    @property
    def matrix_tile_bytes(self) -> int:
        return self.tile_m * self.tile_k * 2

    @property
    def vector_tile_bytes(self) -> int:
        return self.tile_m * 2

    @property
    def result_tile_bytes(self) -> int:
        return self.tile_k * 2

    @property
    def pacc_lanes(self) -> int:
        return self.tile_k

    @property
    def pacc_bytes(self) -> int:
        return self.pacc_lanes * 4
