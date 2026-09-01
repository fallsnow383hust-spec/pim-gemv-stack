"""Research software stack for VA-based AiM-style PIM GEMV."""

from .model import (
    AddressMode,
    GemvProblem,
    HardwareContext,
    PagePolicy,
    Phase,
    TileOrder,
)
from .cpu_backend import cpu_gemm_from_packed
from .packing import PackedWeights, pack_weights, unpack_weights
from .plan import PIMPlan, compile_plan
from .runtime import PIMRuntime, RuntimeBuffers, allocate_runtime_buffers

__all__ = [
    "AddressMode",
    "GemvProblem",
    "HardwareContext",
    "PagePolicy",
    "Phase",
    "TileOrder",
    "PackedWeights",
    "pack_weights",
    "unpack_weights",
    "cpu_gemm_from_packed",
    "PIMPlan",
    "compile_plan",
    "PIMRuntime",
    "RuntimeBuffers",
    "allocate_runtime_buffers",
]
