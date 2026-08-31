"""Public data model shared by compiler, runtime, trace, and simulator."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Schedule(str, Enum):
    ACTIVATION_STATIONARY = "as"
    OUTPUT_STATIONARY = "os"
    BOUNDED_OUTPUT_STATIONARY = "bos"


class Phase(str, Enum):
    FIRST = "FIRST"
    ACC = "ACC"
    LAST = "LAST"
    SINGLE = "SINGLE"

    @property
    def first_k(self) -> bool:
        return self in (Phase.FIRST, Phase.SINGLE)

    @property
    def last_k(self) -> bool:
        return self in (Phase.LAST, Phase.SINGLE)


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
    native_bf16_lanes: int = 16
    parallel_output_pus: int = 32
    accumulator_slots: int = 4
    layout: str = "AIM_PACKED_V1"

    def validate(self) -> None:
        if self.tile_m != 32 or self.tile_k != 32:
            raise ValueError("This artifact implements the fixed 32x32 ISA tile")
        if self.native_bf16_lanes <= 0 or self.parallel_output_pus <= 0:
            raise ValueError("Native lane/PU counts must be positive")
        if self.tile_k % self.native_bf16_lanes:
            raise ValueError("tile_k must be divisible by native_bf16_lanes")
        if self.tile_m % self.parallel_output_pus:
            raise ValueError("tile_m must be divisible by parallel_output_pus")

    @property
    def native_mac_waves(self) -> int:
        return (self.tile_k // self.native_bf16_lanes) * (
            self.tile_m // self.parallel_output_pus
        )

    @property
    def matrix_tile_bytes(self) -> int:
        return self.tile_m * self.tile_k * 2

    @property
    def vector_tile_bytes(self) -> int:
        return self.tile_k * 2

    @property
    def result_tile_bytes(self) -> int:
        return self.tile_m * 2
