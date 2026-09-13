"""Page-aligned BF16 column-major storage for logical ``A[M,K]``."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .bf16 import fp32_to_bf16
from .model import GemvProblem, HardwareContext, MatrixLayout


DEFAULT_ALIGNMENT = 4096


def aligned_array(
    shape: tuple[int, ...] | int,
    dtype: np.dtype | type,
    *,
    alignment: int = DEFAULT_ALIGNMENT,
    zero: bool = True,
    order: str = "C",
) -> np.ndarray:
    """Return an aligned C- or Fortran-order NumPy array."""

    normalized_shape = (shape,) if isinstance(shape, int) else tuple(shape)
    normalized_dtype = np.dtype(dtype)
    count = int(np.prod(normalized_shape, dtype=np.int64))
    nbytes = count * normalized_dtype.itemsize
    raw = np.empty(nbytes + alignment, dtype=np.uint8)
    offset = (-int(raw.ctypes.data)) % alignment
    data = raw[offset : offset + nbytes].view(normalized_dtype).reshape(
        normalized_shape, order=order
    )
    if zero:
        data.fill(0)
    return data


@dataclass
class ColumnMajorMatrix:
    """Ordinary column-major ``A[LDM,Kpad]`` storage.

    ``LDM`` pads the M/reduction dimension to a multiple of 32.  Consequently
    every PU-owned 32-element column slice is a safe, contiguous 64-byte
    transfer.  K is padded only to keep the fixed output-column tile shape;
    ``valid_outputs`` disables tail PUs.
    """

    data: np.ndarray
    problem: GemvProblem
    hardware: HardwareContext

    @property
    def m_tiles(self) -> int:
        return self.ldm_elements // self.hardware.tile_m

    @property
    def k_tiles(self) -> int:
        return int(self.data.shape[1]) // self.hardware.tile_k

    @property
    def nbytes(self) -> int:
        return int(self.data.nbytes)

    @property
    def host_va(self) -> int:
        return int(self.data.ctypes.data)

    @property
    def ldm_elements(self) -> int:
        return int(self.data.shape[0])

    @property
    def ldm_bytes(self) -> int:
        return self.ldm_elements * 2

    def tile(self, mb: int, kb: int) -> np.ndarray:
        """Materialize logical ``A[mb, kb]`` as a 32x32 tile for checking."""

        hw = self.hardware
        m0 = mb * hw.tile_m
        k0 = kb * hw.tile_k
        return self.data[m0 : m0 + hw.tile_m, k0 : k0 + hw.tile_k].copy()

    def tile_host_va(self, mb: int, kb: int) -> int:
        element_offset = (
            kb * self.hardware.tile_k * self.ldm_elements
            + mb * self.hardware.tile_m
        )
        return self.host_va + element_offset * 2

    def pu_column_host_va(self, mb: int, kb: int, pu_id: int) -> int:
        if not 0 <= pu_id < self.hardware.tile_k:
            raise IndexError("PU column is out of bounds")
        return self.tile_host_va(mb, kb) + pu_id * self.ldm_bytes

    def element_host_va(self, m: int, k: int) -> int:
        if not 0 <= m < self.problem.m or not 0 <= k < self.problem.k:
            raise IndexError("logical matrix index is out of bounds")
        return self.host_va + (k * self.ldm_elements + m) * 2


MatrixStorage = ColumnMajorMatrix
WeightStorage = ColumnMajorMatrix


def column_major_shape(
    problem: GemvProblem, hardware: HardwareContext
) -> tuple[int, int]:
    padded_m = ((problem.m + hardware.tile_m - 1) // hardware.tile_m) * hardware.tile_m
    padded_k = ((problem.k + hardware.tile_k - 1) // hardware.tile_k) * hardware.tile_k
    return padded_m, padded_k


def allocate_column_major_matrix(
    problem: GemvProblem,
    hardware: HardwareContext,
    *,
    zero: bool = True,
) -> ColumnMajorMatrix:
    problem.validate()
    hardware.validate()
    if hardware.matrix_layout != MatrixLayout.COLUMN_MAJOR:
        raise ValueError("only column-major matrix storage is supported")
    data = aligned_array(
        column_major_shape(problem, hardware), np.uint16, zero=zero, order="F"
    )
    return ColumnMajorMatrix(data=data, problem=problem, hardware=hardware)


def store_column_major_matrix(
    matrix: np.ndarray,
    hardware: HardwareContext | None = None,
    *,
    alpha: float = 1.0,
    beta: float = 0.0,
) -> ColumnMajorMatrix:
    """Store logical ``A[M,K]`` in standard column-major order."""

    hw = hardware or HardwareContext()
    source = np.asarray(matrix, dtype=np.float32)
    if source.ndim != 2:
        raise ValueError("matrix must have shape [M,K]")
    problem = GemvProblem(int(source.shape[0]), int(source.shape[1]), alpha, beta)
    stored = allocate_column_major_matrix(problem, hw, zero=True)
    stored.data[: problem.m, : problem.k] = fp32_to_bf16(source)
    return stored


def logical_matrix_bits(storage: ColumnMajorMatrix) -> np.ndarray:
    """Return logical, unpadded BF16 ``A[M,K]``."""

    return storage.data[: storage.problem.m, : storage.problem.k].copy()
