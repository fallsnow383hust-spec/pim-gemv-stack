"""Bind a PIMPlan to buffers, real host pointers, and architectural VAs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

import numpy as np

from .bf16 import bf16_to_fp32, fp32_to_bf16
from .model import AddressMode, GemvProblem, PagePolicy, WeightLayout
from .packing import (
    WeightStorage,
    aligned_array,
    allocate_packed_weights,
    allocate_row_major_weights,
    pack_weights,
    store_row_major_weights,
)
from .plan import PIMPlan
from .vm import (
    Allocation,
    MappingSegment,
    PageTable,
    create_allocations,
    create_mapping_segments,
    page_interval_record,
)


@dataclass
class RuntimeBuffers:
    weights: WeightStorage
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
    allocation: str
    allocation_offset: int
    va: int
    host_va: int
    length: int
    pages: tuple[dict, ...]
    segment_index: int | None = None
    pu_id: int | None = None
    logical_row: int | None = None

    def to_json(self) -> dict:
        value = {
            "operand": self.operand,
            "access": self.access,
            "allocation": self.allocation,
            "allocation_offset": self.allocation_offset,
            "allocation_offset_hex": hex(self.allocation_offset),
            "va": self.va,
            "va_hex": hex(self.va),
            "host_va": self.host_va,
            "host_va_hex": hex(self.host_va),
            "length": self.length,
            "pages": list(self.pages),
        }
        if self.segment_index is not None:
            value["segment_index"] = self.segment_index
        if self.pu_id is not None:
            value["pu_id"] = self.pu_id
        if self.logical_row is not None:
            value["logical_row"] = self.logical_row
        return value


@dataclass(frozen=True)
class PULane:
    """One active PU's matrix-row operand derived from the ISA base address."""

    pu_id: int
    logical_output_row: int
    matrix_va: int
    matrix_host_va: int
    allocation_offset: int
    transfer_bytes: int
    valid_bytes: int

    def to_json(self) -> dict:
        return {
            "pu_id": self.pu_id,
            "logical_output_row": self.logical_output_row,
            "matrix_va": self.matrix_va,
            "matrix_va_hex": hex(self.matrix_va),
            "matrix_host_va": self.matrix_host_va,
            "allocation_offset": self.allocation_offset,
            "transfer_bytes": self.transfer_bytes,
            "valid_bytes": self.valid_bytes,
        }


@dataclass(frozen=True)
class BoundOperation:
    seq: int
    pc: int
    asid: int
    asm_id: str
    asm: str
    cfg_id: int
    phase: str
    initializes_accumulator: bool
    writes_result: bool
    mb: int
    kb: int
    valid_rows: int
    valid_cols: int
    weight_layout: str
    matrix_row_stride_bytes: int
    matrix_va: int
    vector_va: int
    result_va: int
    matrix_host_va: int
    vector_host_va: int
    result_host_va: int
    address_derivation: dict
    footprints: tuple[Footprint, ...]
    pu_lanes: tuple[PULane, ...]

    def to_json(self) -> dict:
        return {
            "event": "PIM_OP",
            "seq": self.seq,
            "pc": self.pc,
            "pc_hex": hex(self.pc),
            "asid": self.asid,
            "asm_id": self.asm_id,
            "asm": self.asm,
            "cfg_id": self.cfg_id,
            "phase": self.phase,
            "initializes_accumulator": self.initializes_accumulator,
            "writes_result": self.writes_result,
            "mb": self.mb,
            "kb": self.kb,
            "valid_rows": self.valid_rows,
            "valid_cols": self.valid_cols,
            "weight_layout": self.weight_layout,
            "matrix_row_stride_bytes": self.matrix_row_stride_bytes,
            "matrix_va": self.matrix_va,
            "matrix_va_hex": hex(self.matrix_va),
            "vector_va": self.vector_va,
            "vector_va_hex": hex(self.vector_va),
            "result_va": self.result_va,
            "result_va_hex": hex(self.result_va),
            "matrix_host_va": self.matrix_host_va,
            "vector_host_va": self.vector_host_va,
            "result_host_va": self.result_host_va,
            "address_derivation": self.address_derivation,
            "footprints": [fp.to_json() for fp in self.footprints],
            "pu_lane_mapping": {
                "active_lanes": len(self.pu_lanes),
                "logical_output_row_base": self.mb * 32,
                "lane_va_formula": "matrix_va + pu_id * matrix_row_stride_bytes",
                "matrix_row_stride_bytes": self.matrix_row_stride_bytes,
                "transfer_bytes_per_lane": 64,
                "valid_bytes_per_lane": self.valid_cols * 2,
            },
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
    """Allocate the selected weight layout and padded BF16 activation/result."""

    if weights is None:
        if hardware.weight_layout == WeightLayout.PACKED:
            stored = allocate_packed_weights(problem, hardware, zero=not trace_only)
        else:
            stored = allocate_row_major_weights(problem, hardware, zero=not trace_only)
    else:
        if hardware.weight_layout == WeightLayout.PACKED:
            stored = pack_weights(weights, hardware, alpha=problem.alpha, beta=problem.beta)
        else:
            stored = store_row_major_weights(
                weights, hardware, alpha=problem.alpha, beta=problem.beta
            )
        if stored.problem.m != problem.m or stored.problem.k != problem.k:
            raise ValueError("weight shape does not match problem")

    padded_k = stored.k_tiles * hardware.tile_k
    padded_m = stored.m_tiles * hardware.tile_m
    x_bits = aligned_array(padded_k, np.uint16, zero=True)
    y_bits = aligned_array(padded_m, np.uint16, zero=True)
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
    return RuntimeBuffers(weights=stored, vector=x_bits, result=y_bits)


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
        if buffers.weights.hardware.weight_layout != plan.hardware.weight_layout:
            raise ValueError("buffer layout does not match PIMPlan")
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

    def _footprint(
        self,
        operand: str,
        access: str,
        allocation: Allocation,
        offset: int,
        length: int,
        *,
        segment_index: int | None = None,
        pu_id: int | None = None,
        logical_row: int | None = None,
    ) -> Footprint:
        va = allocation.va + offset
        host_va = allocation.host_va + offset
        pages = tuple(
            page_interval_record(pte, va, length)
            for pte in self.page_table.cover(va, length)
        )
        return Footprint(
            operand=operand,
            access=access,
            allocation=allocation.name,
            allocation_offset=offset,
            va=va,
            host_va=host_va,
            length=length,
            pages=pages,
            segment_index=segment_index,
            pu_id=pu_id,
            logical_row=logical_row,
        )

    def iter_operations(self) -> Iterator[BoundOperation]:
        hw = self.plan.hardware
        weights = self.allocations["weights"]
        vector = self.allocations["vector"]
        result = self.allocations["result"]
        storage = self.buffers.weights
        for template in self.plan.operations:
            cfg = self.plan.configs[template.cfg_id]
            if hw.weight_layout == WeightLayout.PACKED:
                matrix_offset = (
                    template.mb * self.plan.k_tiles + template.kb
                ) * hw.matrix_tile_bytes
                matrix_formula = "(mb * K_tiles + kb) * 2048"
            else:
                matrix_offset = (
                    template.mb * hw.tile_m * storage.lda_elements
                    + template.kb * hw.tile_k
                ) * 2
                matrix_formula = "((mb * 32) * lda_elements + kb * 32) * 2"
            vector_offset = template.kb * hw.vector_tile_bytes
            result_offset = template.mb * hw.result_tile_bytes
            matrix_va = weights.va + matrix_offset
            vector_va = vector.va + vector_offset
            result_va = result.va + result_offset
            matrix_host = weights.host_va + matrix_offset
            vector_host = vector.host_va + vector_offset
            result_host = result.host_va + result_offset

            pu_lanes = tuple(
                PULane(
                    pu_id=pu_id,
                    logical_output_row=template.mb * hw.tile_m + pu_id,
                    matrix_va=matrix_va + pu_id * cfg.matrix_row_stride_bytes,
                    matrix_host_va=matrix_host + pu_id * cfg.matrix_row_stride_bytes,
                    allocation_offset=matrix_offset + pu_id * cfg.matrix_row_stride_bytes,
                    transfer_bytes=hw.vector_tile_bytes,
                    valid_bytes=cfg.valid_cols * 2,
                )
                for pu_id in range(cfg.valid_rows)
            )
            if hw.weight_layout == WeightLayout.PACKED:
                matrix_footprints = [
                    self._footprint(
                        "matrix",
                        "R",
                        weights,
                        matrix_offset,
                        cfg.valid_rows * hw.vector_tile_bytes,
                    )
                ]
            else:
                matrix_footprints = [
                    self._footprint(
                        "matrix",
                        "R",
                        weights,
                        lane.allocation_offset,
                        lane.transfer_bytes,
                        segment_index=lane.pu_id,
                        pu_id=lane.pu_id,
                        logical_row=lane.logical_output_row,
                    )
                    for lane in pu_lanes
                ]
            footprints: list[Footprint] = [
                *matrix_footprints,
                self._footprint("vector", "R", vector, vector_offset, hw.vector_tile_bytes),
            ]
            if template.phase.initializes_accumulator and self.plan.problem.beta == 1.0:
                access = "RW" if template.phase.writes_result else "R"
                footprints.append(
                    self._footprint("result", access, result, result_offset, cfg.valid_rows * 2)
                )
            elif template.phase.writes_result:
                footprints.append(
                    self._footprint("result", "W", result, result_offset, cfg.valid_rows * 2)
                )

            asm_id = f"pim_gemv_{template.phase.value.lower()}"
            asm = (
                f"pim.gemv.{template.phase.value.lower()} "
                f"matrix={matrix_va:#x}, vector={vector_va:#x}, "
                f"result={result_va:#x}, cfg={template.cfg_id}"
            )
            yield BoundOperation(
                seq=template.ordinal,
                pc=self.plan.pc_for_phase(template.phase),
                asid=self.asid,
                asm_id=asm_id,
                asm=asm,
                cfg_id=template.cfg_id,
                phase=template.phase.value,
                initializes_accumulator=template.phase.initializes_accumulator,
                writes_result=template.phase.writes_result,
                mb=template.mb,
                kb=template.kb,
                valid_rows=cfg.valid_rows,
                valid_cols=cfg.valid_cols,
                weight_layout=hw.weight_layout.value,
                matrix_row_stride_bytes=cfg.matrix_row_stride_bytes,
                matrix_va=matrix_va,
                vector_va=vector_va,
                result_va=result_va,
                matrix_host_va=matrix_host,
                vector_host_va=vector_host,
                result_host_va=result_host,
                address_derivation={
                    "matrix": {
                        "formula": matrix_formula,
                        "offset": matrix_offset,
                        "row_stride_bytes": cfg.matrix_row_stride_bytes,
                        "derived_lane_formula": "matrix_va + pu_id * matrix_row_stride_bytes",
                    },
                    "vector": {"formula": "kb * 64", "offset": vector_offset},
                    "result": {"formula": "mb * 64", "offset": result_offset},
                },
                footprints=tuple(footprints),
                pu_lanes=pu_lanes,
            )

    def execute_reference(self) -> np.ndarray:
        """Execute the exact PIMPlan with BF16 inputs and FP32 accumulation."""

        hw = self.plan.hardware
        accum = np.zeros(hw.tile_m, dtype=np.float32)
        active_mb: int | None = None
        for operation in self.iter_operations():
            mb, kb = operation.mb, operation.kb
            vm, vk = operation.valid_rows, operation.valid_cols
            if operation.initializes_accumulator:
                if active_mb is not None:
                    raise RuntimeError("M-major lowering attempted to reuse the sole accumulator")
                active_mb = mb
                if self.plan.problem.beta == 1.0:
                    y0 = mb * hw.tile_m
                    accum[:vm] = bf16_to_fp32(self.buffers.result[y0 : y0 + vm])
                    accum[vm:].fill(0.0)
                else:
                    accum.fill(0.0)
            elif active_mb != mb:
                raise RuntimeError("ACC/FINAL does not target the live output accumulator")
            tile = bf16_to_fp32(self.buffers.weights.tile(mb, kb))
            x0 = kb * hw.tile_k
            x_chunk = bf16_to_fp32(self.buffers.vector[x0 : x0 + hw.tile_k])
            accum[:vm] += tile[:vm, :vk] @ x_chunk[:vk]
            if operation.writes_result:
                y0 = mb * hw.tile_m
                self.buffers.result[y0 : y0 + vm] = fp32_to_bf16(accum[:vm])
                active_mb = None
        if active_mb is not None:
            raise RuntimeError("PIMPlan ended with an unfinished accumulator")
        return bf16_to_fp32(self.buffers.result[: self.plan.problem.m]).copy()


def dense_reference_from_storage(buffers: RuntimeBuffers) -> np.ndarray:
    """Tile-order-independent golden result using either BF16 layout."""

    stored = buffers.weights
    hw = stored.hardware
    problem = stored.problem
    output = np.zeros(problem.m, dtype=np.float32)
    if problem.beta == 1.0:
        output[:] = bf16_to_fp32(buffers.result[: problem.m])
    for mb in range(stored.m_tiles):
        m0 = mb * hw.tile_m
        vm = min(hw.tile_m, problem.m - m0)
        partial = output[m0 : m0 + vm]
        for kb in range(stored.k_tiles):
            k0 = kb * hw.tile_k
            vk = min(hw.tile_k, problem.k - k0)
            tile = bf16_to_fp32(stored.tile(mb, kb))
            x = bf16_to_fp32(buffers.vector[k0 : k0 + vk])
            partial += tile[:vm, :vk] @ x
        output[m0 : m0 + vm] = partial
    return bf16_to_fp32(fp32_to_bf16(output))


def dense_reference_from_packed(buffers: RuntimeBuffers) -> np.ndarray:
    """Backward-compatible alias for the layout-independent golden model."""

    return dense_reference_from_storage(buffers)
