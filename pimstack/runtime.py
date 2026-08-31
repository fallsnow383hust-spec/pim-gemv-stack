"""Bind a PIMPlan to buffers, real host pointers, and architectural VAs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

import numpy as np

from .bf16 import bf16_to_fp32, fp32_to_bf16
from .model import AddressMode, GemvProblem, PagePolicy
from .packing import PackedWeights, allocate_packed_weights, pack_weights
from .plan import PIMPlan
from .vm import Allocation, MappingSegment, PageTable, create_allocations, create_mapping_segments


@dataclass
class RuntimeBuffers:
    weights: PackedWeights
    vector: np.ndarray
    result: np.ndarray

    @property
    def vector_host_va(self) -> int:
        return int(self.vector.ctypes.data)

    @property
    def result_host_va(self) -> int:
        return int(self.result.ctypes.data)


@dataclass(frozen=True)
class Footprint:
    operand: str
    access: str
    va: int
    host_va: int
    length: int
    required_now: bool

    def to_json(self) -> dict:
        return {
            "operand": self.operand,
            "access": self.access,
            "va": self.va,
            "va_hex": hex(self.va),
            "host_va": self.host_va,
            "host_va_hex": hex(self.host_va),
            "length": self.length,
            "required_now": self.required_now,
        }


@dataclass(frozen=True)
class BoundOperation:
    seq: int
    pc: int
    asid: int
    cfg_id: int
    phase: str
    first_k: bool
    last_k: bool
    mb: int
    kb: int
    valid_rows: int
    valid_cols: int
    matrix_va: int
    vector_va: int
    result_va: int
    matrix_host_va: int
    vector_host_va: int
    result_host_va: int
    native_mac_waves: int
    footprints: tuple[Footprint, ...]

    def to_json(self) -> dict:
        return {
            "event": "PIM_OP",
            "seq": self.seq,
            "pc": self.pc,
            "pc_hex": hex(self.pc),
            "asid": self.asid,
            "cfg_id": self.cfg_id,
            "phase": self.phase,
            "first_k": self.first_k,
            "last_k": self.last_k,
            "mb": self.mb,
            "kb": self.kb,
            "valid_rows": self.valid_rows,
            "valid_cols": self.valid_cols,
            "matrix_va": self.matrix_va,
            "matrix_va_hex": hex(self.matrix_va),
            "vector_va": self.vector_va,
            "vector_va_hex": hex(self.vector_va),
            "result_va": self.result_va,
            "result_va_hex": hex(self.result_va),
            "matrix_host_va": self.matrix_host_va,
            "vector_host_va": self.vector_host_va,
            "result_host_va": self.result_host_va,
            "native_mac_waves": self.native_mac_waves,
            "footprints": [fp.to_json() for fp in self.footprints],
        }


def allocate_runtime_buffers(
    problem: GemvProblem,
    hardware,
    *,
    weights: np.ndarray | None = None,
    vector: np.ndarray | None = None,
    result: np.ndarray | None = None,
    trace_only: bool = False,
) -> RuntimeBuffers:
    """Allocate persistent packed weights and padded BF16 activation/result."""

    if weights is None:
        packed = allocate_packed_weights(problem, hardware, zero=not trace_only)
    else:
        packed = pack_weights(weights, hardware, alpha=problem.alpha, beta=problem.beta)
        if packed.problem.m != problem.m or packed.problem.k != problem.k:
            raise ValueError("weight shape does not match problem")

    padded_k = packed.k_tiles * hardware.tile_k
    padded_m = packed.m_tiles * hardware.tile_m
    x_bits = np.zeros(padded_k, dtype=np.uint16)
    y_bits = np.zeros(padded_m, dtype=np.uint16)
    if vector is not None:
        source = np.asarray(vector, dtype=np.float32).reshape(-1)
        if source.size != problem.k:
            raise ValueError("vector length must equal K")
        x_bits[: problem.k] = fp32_to_bf16(source)
    if result is not None:
        source = np.asarray(result, dtype=np.float32).reshape(-1)
        if source.size != problem.m:
            raise ValueError("result length must equal M")
        y_bits[: problem.m] = fp32_to_bf16(source)
    return RuntimeBuffers(weights=packed, vector=x_bits, result=y_bits)


class PIMRuntime:
    def __init__(
        self,
        plan: PIMPlan,
        buffers: RuntimeBuffers,
        *,
        page_policy: PagePolicy = PagePolicy.BASE_4K,
        address_mode: AddressMode = AddressMode.REPLAY,
        asid: int = 1,
    ) -> None:
        plan.validate()
        if buffers.weights.problem.m != plan.problem.m or buffers.weights.problem.k != plan.problem.k:
            raise ValueError("buffers do not match PIMPlan")
        if address_mode == AddressMode.HOST and page_policy != PagePolicy.BASE_4K:
            raise ValueError(
                "host address mode only guarantees honest 4K replay; use replay mode for huge/mixed pages"
            )
        self.plan = plan
        self.buffers = buffers
        self.page_policy = page_policy
        self.address_mode = address_mode
        self.asid = asid

        raw = [
            ("weights", buffers.weights.host_va, buffers.weights.nbytes),
            ("vector", buffers.vector_host_va, int(buffers.vector.nbytes)),
            ("result", buffers.result_host_va, int(buffers.result.nbytes)),
        ]
        allocations = create_allocations(raw, address_mode=address_mode, page_policy=page_policy)
        self.allocations: dict[str, Allocation] = {item.name: item for item in allocations}
        self.mapping_segments: list[MappingSegment] = create_mapping_segments(allocations, page_policy)
        self.page_table = PageTable(self.mapping_segments)

    def iter_operations(self) -> Iterator[BoundOperation]:
        hw = self.plan.hardware
        weights = self.allocations["weights"]
        vector = self.allocations["vector"]
        result = self.allocations["result"]
        for template in self.plan.operations:
            cfg = self.plan.configs[template.cfg_id]
            matrix_offset = (template.mb * self.plan.k_tiles + template.kb) * hw.matrix_tile_bytes
            vector_offset = template.kb * hw.vector_tile_bytes
            result_offset = template.mb * hw.result_tile_bytes
            matrix_va = weights.va + matrix_offset
            vector_va = vector.va + vector_offset
            result_va = result.va + result_offset
            matrix_host = weights.host_va + matrix_offset
            vector_host = vector.host_va + vector_offset
            result_host = result.host_va + result_offset

            if template.phase.first_k and template.phase.last_k:
                result_access = "RW" if self.plan.problem.beta == 1.0 else "W"
                result_required = True
            elif template.phase.first_k and self.plan.problem.beta == 1.0:
                result_access = "R"
                result_required = True
            else:
                result_access = "W"
                result_required = template.phase.last_k

            footprints = (
                Footprint("matrix", "R", matrix_va, matrix_host, hw.matrix_tile_bytes, True),
                Footprint("vector", "R", vector_va, vector_host, hw.vector_tile_bytes, True),
                Footprint(
                    "result",
                    result_access,
                    result_va,
                    result_host,
                    cfg.valid_cols * 2,
                    result_required,
                ),
            )
            yield BoundOperation(
                seq=template.ordinal,
                pc=self.plan.static_pc,
                asid=self.asid,
                cfg_id=template.cfg_id,
                phase=template.phase.value,
                first_k=template.phase.first_k,
                last_k=template.phase.last_k,
                mb=template.mb,
                kb=template.kb,
                valid_rows=cfg.valid_rows,
                valid_cols=cfg.valid_cols,
                matrix_va=matrix_va,
                vector_va=vector_va,
                result_va=result_va,
                matrix_host_va=matrix_host,
                vector_host_va=vector_host,
                result_host_va=result_host,
                native_mac_waves=hw.native_mac_waves,
                footprints=footprints,
            )

    def execute_reference(self) -> np.ndarray:
        """Execute the exact PIMPlan with BF16 inputs and FP32 accumulation."""

        hw = self.plan.hardware
        accum = np.zeros((self.plan.m_tiles, hw.tile_m), dtype=np.float32)
        for operation in self.iter_operations():
            mb, kb = operation.mb, operation.kb
            vm, vk = operation.valid_cols, operation.valid_rows
            if operation.first_k:
                if self.plan.problem.beta == 1.0:
                    y0 = mb * hw.tile_m
                    accum[mb, :vm] = bf16_to_fp32(self.buffers.result[y0 : y0 + vm])
                else:
                    accum[mb].fill(0.0)
            tile = bf16_to_fp32(self.buffers.weights.tile(mb, kb))
            x0 = kb * hw.tile_k
            x_chunk = bf16_to_fp32(self.buffers.vector[x0 : x0 + hw.tile_k])
            accum[mb, :vm] += tile[:vm, :vk] @ x_chunk[:vk]
            if operation.last_k:
                y0 = mb * hw.tile_m
                self.buffers.result[y0 : y0 + vm] = fp32_to_bf16(accum[mb, :vm])
        return bf16_to_fp32(self.buffers.result[: self.plan.problem.m]).copy()


def dense_reference_from_packed(buffers: RuntimeBuffers) -> np.ndarray:
    """Schedule-independent golden result using the packed BF16 values."""

    packed = buffers.weights
    hw = packed.hardware
    problem = packed.problem
    output = np.zeros(problem.m, dtype=np.float32)
    if problem.beta == 1.0:
        output[:] = bf16_to_fp32(buffers.result[: problem.m])
    for mb in range(packed.m_tiles):
        m0 = mb * hw.tile_m
        vm = min(hw.tile_m, problem.m - m0)
        partial = output[m0 : m0 + vm]
        for kb in range(packed.k_tiles):
            k0 = kb * hw.tile_k
            vk = min(hw.tile_k, problem.k - k0)
            tile = bf16_to_fp32(packed.tile(mb, kb))
            x = bf16_to_fp32(buffers.vector[k0 : k0 + vk])
            partial += tile[:vm, :vk] @ x
        output[m0 : m0 + vm] = partial
    return bf16_to_fp32(fp32_to_bf16(output))
