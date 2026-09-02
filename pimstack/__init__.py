"""Research software stack for VA-based AiM-style PIM GEMV."""

from .model import (
    AddressMode,
    GemvProblem,
    HardwareContext,
    PagePolicy,
    Phase,
    TileOrder,
    WeightLayout,
)
from .cpu_backend import cpu_gemm_from_packed, cpu_gemm_from_row_major, cpu_gemm_from_storage
from .packing import (
    PackedWeights,
    RowMajorWeights,
    logical_weight_bits,
    pack_weights,
    store_row_major_weights,
    unpack_weights,
)
from .plan import PIMPlan, compile_plan
from .runtime import PIMRuntime, RuntimeBuffers, allocate_runtime_buffers

__all__ = [
    "AddressMode",
    "GemvProblem",
    "HardwareContext",
    "PagePolicy",
    "Phase",
    "TileOrder",
    "WeightLayout",
    "PackedWeights",
    "RowMajorWeights",
    "pack_weights",
    "store_row_major_weights",
    "unpack_weights",
    "logical_weight_bits",
    "cpu_gemm_from_packed",
    "cpu_gemm_from_row_major",
    "cpu_gemm_from_storage",
    "PIMPlan",
    "compile_plan",
    "PIMRuntime",
    "RuntimeBuffers",
    "allocate_runtime_buffers",
]
