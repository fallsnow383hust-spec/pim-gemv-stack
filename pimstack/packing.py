"""Persistent AiM-compatible weight packing.

The architectural matrix operand is logically A[K,M] so x[1,K] @ A[K,M]
produces y[1,M].  AIM_PACKED_V1 stores the equivalent source W[M,K] in
output-major form: one output row is contiguous and can be assigned to one
bank-local PU.  The layout identifier tells the controller how to interpret
the bytes; ordinary framework row-major pointers are never accepted directly.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .bf16 import fp32_to_bf16
from .model import GemvProblem, HardwareContext


@dataclass
class PackedWeights:
    data: np.ndarray
    problem: GemvProblem
    hardware: HardwareContext

    @property
    def m_tiles(self) -> int:
        return self.data.shape[0]

    @property
    def k_tiles(self) -> int:
        return self.data.shape[1]

    @property
    def nbytes(self) -> int:
        return int(self.data.nbytes)

    @property
    def host_va(self) -> int:
        return int(self.data.ctypes.data)

    def tile(self, mb: int, kb: int) -> np.ndarray:
        return self.data[mb, kb]

    def tile_host_va(self, mb: int, kb: int) -> int:
        linear = mb * self.k_tiles + kb
        return self.host_va + linear * self.hardware.matrix_tile_bytes


def packed_shape(problem: GemvProblem, hardware: HardwareContext) -> tuple[int, int, int, int]:
    mt = (problem.m + hardware.tile_m - 1) // hardware.tile_m
    kt = (problem.k + hardware.tile_k - 1) // hardware.tile_k
    return mt, kt, hardware.tile_m, hardware.tile_k


def allocate_packed_weights(
    problem: GemvProblem,
    hardware: HardwareContext,
    *,
    zero: bool = True,
) -> PackedWeights:
    problem.validate()
    hardware.validate()
    shape = packed_shape(problem, hardware)
    data = np.zeros(shape, dtype=np.uint16) if zero else np.empty(shape, dtype=np.uint16)
    return PackedWeights(data=data, problem=problem, hardware=hardware)


def pack_weights(
    weights: np.ndarray,
    hardware: HardwareContext | None = None,
    *,
    alpha: float = 1.0,
    beta: float = 0.0,
) -> PackedWeights:
    """Pack a framework W[M,K] matrix into fixed, zero-padded 32x32 tiles."""

    hw = hardware or HardwareContext()
    source = np.asarray(weights, dtype=np.float32)
    if source.ndim != 2:
        raise ValueError("weights must have shape [M,K]")
    problem = GemvProblem(int(source.shape[0]), int(source.shape[1]), alpha, beta)
    packed = allocate_packed_weights(problem, hw, zero=True)
    bf16 = fp32_to_bf16(source)
    for mb in range(packed.m_tiles):
        m0 = mb * hw.tile_m
        vm = min(hw.tile_m, problem.m - m0)
        for kb in range(packed.k_tiles):
            k0 = kb * hw.tile_k
            vk = min(hw.tile_k, problem.k - k0)
            packed.data[mb, kb, :vm, :vk] = bf16[m0 : m0 + vm, k0 : k0 + vk]
    return packed
