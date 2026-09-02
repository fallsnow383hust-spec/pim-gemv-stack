"""Persistent BF16 weight storage for packed and padded row-major variants.

``PIM_TILE_M32K32_ROW_INNER_V1`` maps framework ``W[M,K]`` to contiguous
32x32 BF16 tiles in ``(M-tile, K-tile)`` order.  Elements *inside* each tile
remain ordinary row-major.  The CPU may therefore consume the same storage
with a tile-aware GEMM kernel.  Physical-address-to-channel/bank/row/column
mapping is a memory-controller concern and is deliberately outside this
software layout.
"""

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
    """Return a NumPy array whose first byte is page aligned.

    The backing over-allocation remains owned through NumPy's ``base`` chain.
    Page alignment makes host-VA traces reproducible at the page-offset level
    and prevents unrelated allocations from sharing the same base page.
    """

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

    def element_host_va(self, m: int, k: int) -> int:
        """Address one logical W[m,k] element in the tiled byte layout."""

        if not 0 <= m < self.problem.m or not 0 <= k < self.problem.k:
            raise IndexError("logical weight index is out of bounds")
        mb, row = divmod(m, self.hardware.tile_m)
        kb, col = divmod(k, self.hardware.tile_k)
        tile_offset = (mb * self.k_tiles + kb) * self.hardware.matrix_tile_bytes
        inner_offset = (row * self.hardware.tile_k + col) * 2
        return self.host_va + tile_offset + inner_offset

    @property
    def lda_elements(self) -> int:
        """Logical leading dimension; packed storage has no physical BLAS lda."""

        return self.problem.k

    @property
    def lda_bytes(self) -> int:
        return self.lda_elements * 2


@dataclass
class RowMajorWeights:
    """Ordinary row-major ``W[M,lda]`` with only K-tail padding.

    Padding ``lda`` to a multiple of 32 BF16 values makes every instruction's
    K chunk a complete, aligned 64-byte lane.  It does not reorder tiles or
    rows, so standard BLAS-style code can consume the logical ``M x K`` matrix
    using the published leading dimension.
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
        """Materialize one logical tile for functional checking only."""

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

    def lane_host_va(self, mb: int, kb: int, pu_id: int) -> int:
        if not 0 <= pu_id < self.hardware.tile_m:
            raise IndexError("PU lane is out of bounds")
        return self.tile_host_va(mb, kb) + pu_id * self.lda_bytes

    def element_host_va(self, m: int, k: int) -> int:
        if not 0 <= m < self.problem.m or not 0 <= k < self.problem.k:
            raise IndexError("logical weight index is out of bounds")
        return self.host_va + (m * self.lda_elements + k) * 2


WeightStorage = PackedWeights | RowMajorWeights


def packed_shape(
    problem: GemvProblem, hardware: HardwareContext
) -> tuple[int, int, int, int]:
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
    data = aligned_array(shape, np.uint16, zero=zero)
    return PackedWeights(data=data, problem=problem, hardware=hardware)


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
        raise ValueError("row-major storage requires a row-major HardwareContext")
    data = aligned_array(row_major_shape(problem, hardware), np.uint16, zero=zero)
    return RowMajorWeights(data=data, problem=problem, hardware=hardware)


def pack_weights(
    weights: np.ndarray,
    hardware: HardwareContext | None = None,
    *,
    alpha: float = 1.0,
    beta: float = 0.0,
) -> PackedWeights:
    """Pack a framework W[M,K] matrix into fixed, zero-padded 32x32 tiles."""

    hw = hardware or HardwareContext(weight_layout=WeightLayout.PACKED)
    if hw.weight_layout != WeightLayout.PACKED:
        raise ValueError("pack_weights requires the packed layout")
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


def store_row_major_weights(
    weights: np.ndarray,
    hardware: HardwareContext | None = None,
    *,
    alpha: float = 1.0,
    beta: float = 0.0,
) -> RowMajorWeights:
    """Store ``W[M,K]`` without tile reordering, with zeroed K-tail padding."""

    hw = hardware or HardwareContext(weight_layout=WeightLayout.ROW_MAJOR)
    if hw.weight_layout != WeightLayout.ROW_MAJOR:
        raise ValueError("store_row_major_weights requires the row-major layout")
    source = np.asarray(weights, dtype=np.float32)
    if source.ndim != 2:
        raise ValueError("weights must have shape [M,K]")
    problem = GemvProblem(int(source.shape[0]), int(source.shape[1]), alpha, beta)
    stored = allocate_row_major_weights(problem, hw, zero=True)
    stored.data[:, : problem.k] = fp32_to_bf16(source)
    return stored


def unpack_weights(packed: PackedWeights) -> np.ndarray:
    """Reconstruct the logical BF16 bit matrix from the shared tiled buffer."""

    hw = packed.hardware
    dense = np.empty((packed.problem.m, packed.problem.k), dtype=np.uint16)
    for mb in range(packed.m_tiles):
        m0 = mb * hw.tile_m
        valid_m = min(hw.tile_m, packed.problem.m - m0)
        for kb in range(packed.k_tiles):
            k0 = kb * hw.tile_k
            valid_k = min(hw.tile_k, packed.problem.k - k0)
            dense[m0 : m0 + valid_m, k0 : k0 + valid_k] = packed.data[
                mb, kb, :valid_m, :valid_k
            ]
    return dense


def logical_weight_bits(storage: WeightStorage) -> np.ndarray:
    """Return the logical BF16 bits independent of the storage layout."""

    if isinstance(storage, RowMajorWeights):
        return storage.data[:, : storage.problem.k].copy()
    return unpack_weights(storage)
