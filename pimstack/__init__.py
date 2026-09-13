"""Research software stack for VA-based AiM-style PIM GEMV."""

from .model import (
    AddressMode,
    GemvProblem,
    HardwareContext,
    PagePolicy,
    TileOrder,
    MatrixLayout,
)
from .cpu_backend import (
    cpu_gemm_from_column_major,
    cpu_gemm_from_storage,
    cpu_vmm_from_storage,
)
from .storage import (
    ColumnMajorMatrix,
    logical_matrix_bits,
    store_column_major_matrix,
)
from .plan import PIMPlan, compile_plan
from .runtime import PIMRuntime, RuntimeBuffers, allocate_runtime_buffers

__all__ = [
    "AddressMode",
    "GemvProblem",
    "HardwareContext",
    "PagePolicy",
    "TileOrder",
    "MatrixLayout",
    "ColumnMajorMatrix",
    "store_column_major_matrix",
    "logical_matrix_bits",
    "cpu_vmm_from_storage",
    "cpu_gemm_from_column_major",
    "cpu_gemm_from_storage",
    "PIMPlan",
    "compile_plan",
    "PIMRuntime",
    "RuntimeBuffers",
    "allocate_runtime_buffers",
]
