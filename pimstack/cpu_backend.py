"""Functional CPU reference for column-major ``x[1,M] @ A[M,K]``."""

from __future__ import annotations

import numpy as np

from .bf16 import bf16_to_fp32, fp32_to_bf16
from .storage import ColumnMajorMatrix


def cpu_vmm_from_storage(
    vectors: np.ndarray,
    matrix: ColumnMajorMatrix,
    *,
    initial: np.ndarray | None = None,
    bf16_output: bool = True,
) -> np.ndarray:
    """Compute ``X[N,M] @ A[M,K]`` with BF16 inputs and FP32 accumulation."""

    source = np.asarray(vectors, dtype=np.float32)
    was_vector = source.ndim == 1
    if was_vector:
        source = source.reshape(1, -1)
    if source.ndim != 2 or source.shape[1] != matrix.problem.m:
        raise ValueError("vectors must have shape [M] or [N,M]")

    x = bf16_to_fp32(fp32_to_bf16(source))
    result = np.zeros((source.shape[0], matrix.problem.k), dtype=np.float32)
    if matrix.problem.beta == 1.0:
        if initial is None:
            raise ValueError("beta=1 requires an initial result")
        init = np.asarray(initial, dtype=np.float32)
        if init.shape == (matrix.problem.k,):
            init = np.broadcast_to(init, result.shape)
        if init.shape != result.shape:
            raise ValueError("initial result has incompatible shape")
        result[:] = bf16_to_fp32(fp32_to_bf16(init))

    hw = matrix.hardware
    for kb in range(matrix.k_tiles):
        k0 = kb * hw.tile_k
        valid_outputs = min(hw.tile_k, matrix.problem.k - k0)
        output_tile = result[:, k0 : k0 + valid_outputs]
        for mb in range(matrix.m_tiles):
            m0 = mb * hw.tile_m
            valid_m = min(hw.tile_m, matrix.problem.m - m0)
            tile = bf16_to_fp32(matrix.tile(mb, kb)[:valid_m, :valid_outputs])
            output_tile += x[:, m0 : m0 + valid_m] @ tile

    if bf16_output:
        result = bf16_to_fp32(fp32_to_bf16(result))
    return result[0] if was_vector else result


def cpu_gemm_from_storage(
    activations: np.ndarray,
    matrix: ColumnMajorMatrix,
    *,
    bf16_output: bool = True,
) -> np.ndarray:
    """Compatibility wrapper for batched vector-matrix multiplication."""

    return cpu_vmm_from_storage(activations, matrix, bf16_output=bf16_output)


cpu_gemm_from_column_major = cpu_gemm_from_storage
