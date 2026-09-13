"""Small, explicit BF16 helpers.

NumPy does not expose a portable BF16 dtype.  The prototype stores BF16 values
as uint16 bit patterns and converts through float32 for reference execution.
"""

from __future__ import annotations

import numpy as np


def fp32_to_bf16(values: np.ndarray) -> np.ndarray:
    """Convert float32 to BF16 bits using round-to-nearest-even."""

    fp = np.asarray(values, dtype=np.float32)
    bits = fp.view(np.uint32)
    rounding_bias = np.uint32(0x7FFF) + ((bits >> np.uint32(16)) & np.uint32(1))
    rounded = ((bits + rounding_bias) >> np.uint32(16)).astype(np.uint16)
    # Integer rounding must not turn a NaN into infinity or wrap its payload.
    nan = ((bits & np.uint32(0x7F800000)) == np.uint32(0x7F800000)) & (
        (bits & np.uint32(0x007FFFFF)) != 0
    )
    return np.where(nan, (bits >> np.uint32(16)).astype(np.uint16) | np.uint16(0x0040), rounded)


def bf16_to_fp32(bits: np.ndarray) -> np.ndarray:
    """Expand uint16 BF16 bit patterns into float32 values."""

    raw = np.asarray(bits, dtype=np.uint16).astype(np.uint32) << np.uint32(16)
    return raw.view(np.float32)


def zeros_bf16(shape: tuple[int, ...] | int) -> np.ndarray:
    return np.zeros(shape, dtype=np.uint16)
