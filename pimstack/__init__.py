"""Research software stack for VA-based AiM-style PIM GEMV."""

from .model import (
    AddressMode,
    GemvProblem,
    HardwareContext,
    PagePolicy,
    Phase,
    Schedule,
)
from .packing import PackedWeights, pack_weights
from .plan import PIMPlan, compile_plan
from .runtime import PIMRuntime, RuntimeBuffers, allocate_runtime_buffers

__all__ = [
    "AddressMode",
    "GemvProblem",
    "HardwareContext",
    "PagePolicy",
    "Phase",
    "Schedule",
    "PackedWeights",
    "pack_weights",
    "PIMPlan",
    "compile_plan",
    "PIMRuntime",
    "RuntimeBuffers",
    "allocate_runtime_buffers",
]
