"""Functional CPU backend that consumes the shared PIM tiled weight buffer.

This is a correctness backend, not an AMX/AVX-512 performance kernel.  Its
purpose is to prove that CPU GEMM and PIM GEMV can read one physical weight
copy when both understand the public tiled layout.
"""

from __future__ import annotations

import numpy as np

from .bf16 import bf16_to_fp32, fp32_to_bf16
from .packing import PackedWeights


def cpu_gemm_from_packed(
    activations: np.ndarray,
    weights: PackedWeights,
    *,
    bf16_output: bool = True,
) -> np.ndarray:
    """Compute ``X[N,K] @ W[M,K].T`` directly from tiled BF16 storage.

    Input floats are rounded to BF16, products accumulate in FP32, and output
    is optionally rounded to BF16.  No dense weight reconstruction occurs.
    """

    source = np.asarray(activations, dtype=np.float32)
    was_vector = source.ndim == 1
    if was_vector:
        source = source.reshape(1, -1)
    if source.ndim != 2 or source.shape[1] != weights.problem.k:
        raise ValueError("activations must have shape [K] or [N,K]")

    x = bf16_to_fp32(fp32_to_bf16(source))
    result = np.zeros((source.shape[0], weights.problem.m), dtype=np.float32)
    hw = weights.hardware
    for mb in range(weights.m_tiles):
        m0 = mb * hw.tile_m
        valid_m = min(hw.tile_m, weights.problem.m - m0)
        output_tile = result[:, m0 : m0 + valid_m]
        for kb in range(weights.k_tiles):
            k0 = kb * hw.tile_k
            valid_k = min(hw.tile_k, weights.problem.k - k0)
            weight_tile = bf16_to_fp32(weights.tile(mb, kb)[:valid_m, :valid_k])
            output_tile += x[:, k0 : k0 + valid_k] @ weight_tile.T

    if bf16_output:
        result = bf16_to_fp32(fp32_to_bf16(result))
    return result[0] if was_vector else result
