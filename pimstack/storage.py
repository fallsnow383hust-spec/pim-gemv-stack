"""Page-aligned BF16 row-major weight storage with K-tail padding only."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .bf16 import fp32_to_bf16
from .model import GemvProblem, HardwareContext, WeightLayout


DEFAULT_ALIGNMENT = 4096


def aligned_array(
    shape: tuple[int, ...] | int,
    dtype: np.dtype | type,
    *,
    alignment: int = DEFAULT_ALIGNMENT,
    zero: bool = True,
) -> np.ndarray:
    """Return a NumPy array whose first byte is page aligned."""

    normalized_shape = (shape,) if isinstance(shape, int) else tuple(shape)
    normalized_dtype = np.dtype(dtype)
    count = int(np.prod(normalized_shape, dtype=np.int64))
    nbytes = count * normalized_dtype.itemsize
    raw = np.empty(nbytes + alignment, dtype=np.uint8)
    offset = (-int(raw.ctypes.data)) % alignment
    data = raw[offset : offset + nbytes].view(normalized_dtype).reshape(normalized_shape)
    if zero:
        data.fill(0)
    return data


@dataclass
class RowMajorWeights:
    """Ordinary ``W[M,lda]`` storage with zeroed K-tail padding.

    ``lda`` is rounded up to a multiple of 32 BF16 values.  This makes each
    32-element K chunk a complete 64-byte region without changing the order
    of logical matrix elements.  A normal CPU BLAS/kernel may consume the
    same allocation using the published leading dimension.
    """

    data: np.ndarray
    problem: GemvProblem
    hardware: HardwareContext

    @property
    def m_tiles(self) -> int:
        return (self.problem.m + self.hardware.tile_m - 1) // self.hardware.tile_m

    @property
    def k_tiles(self) -> int:
        return self.lda_elements // self.hardware.tile_k

    @property
    def nbytes(self) -> int:
        return int(self.data.nbytes)

    @property
    def host_va(self) -> int:
        return int(self.data.ctypes.data)

    @property
    def lda_elements(self) -> int:
        return int(self.data.shape[1])

    @property
    def lda_bytes(self) -> int:
        return self.lda_elements * 2

    def tile(self, mb: int, kb: int) -> np.ndarray:
        """Materialize one logical 32x32 tile for functional checking only."""

        hw = self.hardware
        tile = np.zeros((hw.tile_m, hw.tile_k), dtype=np.uint16)
        m0 = mb * hw.tile_m
        k0 = kb * hw.tile_k
        valid_m = min(hw.tile_m, self.problem.m - m0)
        valid_k = min(hw.tile_k, self.problem.k - k0)
        tile[:valid_m, :valid_k] = self.data[m0 : m0 + valid_m, k0 : k0 + valid_k]
        return tile

    def tile_host_va(self, mb: int, kb: int) -> int:
        element_offset = (
            mb * self.hardware.tile_m * self.lda_elements
            + kb * self.hardware.tile_k
        )
        return self.host_va + element_offset * 2

    def lane_host_va(self, mb: int, kb: int, lane_id: int) -> int:
        if not 0 <= lane_id < self.hardware.tile_m:
            raise IndexError("lane is out of bounds")
        return self.tile_host_va(mb, kb) + lane_id * self.lda_bytes

    def element_host_va(self, m: int, k: int) -> int:
        if not 0 <= m < self.problem.m or not 0 <= k < self.problem.k:
            raise IndexError("logical weight index is out of bounds")
        return self.host_va + (m * self.lda_elements + k) * 2


WeightStorage = RowMajorWeights


def row_major_shape(problem: GemvProblem, hardware: HardwareContext) -> tuple[int, int]:
    padded_k = ((problem.k + hardware.tile_k - 1) // hardware.tile_k) * hardware.tile_k
    return problem.m, padded_k


def allocate_row_major_weights(
    problem: GemvProblem,
    hardware: HardwareContext,
    *,
    zero: bool = True,
) -> RowMajorWeights:
    problem.validate()
    hardware.validate()
    if hardware.weight_layout != WeightLayout.ROW_MAJOR:
        raise ValueError("only row-major weight storage is supported")
    data = aligned_array(row_major_shape(problem, hardware), np.uint16, zero=zero)
    return RowMajorWeights(data=data, problem=problem, hardware=hardware)


def store_row_major_weights(
    weights: np.ndarray,
    hardware: HardwareContext | None = None,
    *,
    alpha: float = 1.0,
    beta: float = 0.0,
) -> RowMajorWeights:
    """Store ``W[M,K]`` without tile reordering, with zeroed K-tail padding."""

    hw = hardware or HardwareContext()
    source = np.asarray(weights, dtype=np.float32)
    if source.ndim != 2:
        raise ValueError("weights must have shape [M,K]")
    problem = GemvProblem(int(source.shape[0]), int(source.shape[1]), alpha, beta)
    stored = allocate_row_major_weights(problem, hw, zero=True)
    stored.data[:, : problem.k] = fp32_to_bf16(source)
    return stored


def logical_weight_bits(storage: RowMajorWeights) -> np.ndarray:
    """Return the logical, unpadded BF16 matrix."""

    return storage.data[:, : storage.problem.k].copy()
