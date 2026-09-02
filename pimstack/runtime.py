"""Bind a PIMPlan to buffers, architectural registers, VAs, and footprints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, TypeAlias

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
from .plan import (
    PACC_LOAD_PC,
    PACC_REGISTER,
    PACC_STORE_PC,
    PACC_ZERO_PC,
    PIM_GEMV_PC,
    PIMPlan,
)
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
    """One active matrix-row address derived from the PIM matrix base."""

    pu_id: int
    logical_output_row: int
    matrix_va: int
    matrix_host_va: int
    allocation_offset: int
    transfer_bytes: int
    valid_bytes: int


@dataclass(frozen=True)
class BoundOperation:
    """One dynamic PIM_GEMV that commits an updated architectural PACC0."""

    seq: int
    event_seq: int
    pc: int
    asid: int
    asm_id: str
    asm: str
    cfg_id: int
    destination_register: str
    source_accumulator_register: str
    mb: int
    kb: int
    first_k_tile: bool
    last_k_tile: bool
    valid_rows: int
    valid_cols: int
    weight_layout: str
    matrix_row_stride_bytes: int
    matrix_va: int
    vector_va: int
    matrix_host_va: int
    vector_host_va: int
    address_derivation: dict
    footprints: tuple[Footprint, ...]
    pu_lanes: tuple[PULane, ...]

    def to_json(self) -> dict:
        return {
            "event": "PIM_OP",
            "seq": self.seq,
            "event_seq": self.event_seq,
            "pc": self.pc,
            "pc_hex": hex(self.pc),
            "static_site_id": "pim_gemv_k_loop_body",
            "dynamic_instance": {
                "mb": self.mb,
                "kb": self.kb,
                "note": "PC identifies the loop-body instruction, not this tile",
            },
            "asid": self.asid,
            "asm_id": self.asm_id,
            "asm": self.asm,
            "cfg_id": self.cfg_id,
            "destination_register": self.destination_register,
            "source_accumulator_register": self.source_accumulator_register,
            "register_result": {
                "register": self.destination_register,
                "lanes": 32,
                "dtype": "fp32",
                "bytes": 128,
                "commit": "architectural",
                "semantics": "PACC0 <- PACC0 + W_tile(BF16) * x_tile(BF16)",
            },
            "mb": self.mb,
            "kb": self.kb,
            "first_k_tile": self.first_k_tile,
            "last_k_tile": self.last_k_tile,
            "valid_rows": self.valid_rows,
            "valid_cols": self.valid_cols,
            "weight_layout": self.weight_layout,
            "matrix_row_stride_bytes": self.matrix_row_stride_bytes,
            "matrix_va": self.matrix_va,
            "matrix_va_hex": hex(self.matrix_va),
            "vector_va": self.vector_va,
            "vector_va_hex": hex(self.vector_va),
            "matrix_host_va": self.matrix_host_va,
            "vector_host_va": self.vector_host_va,
            "address_derivation": self.address_derivation,
            "footprints": [fp.to_json() for fp in self.footprints],
            "matrix_lane_mapping": {
                "active_lanes": len(self.pu_lanes),
                "logical_output_row_base": self.mb * 32,
                "lane_va_formula": "matrix_va + lane_id * matrix_row_stride_bytes",
                "matrix_row_stride_bytes": self.matrix_row_stride_bytes,
                "transfer_bytes_per_lane": 64,
                "valid_bytes_per_lane": self.valid_cols * 2,
            },
        }


@dataclass(frozen=True)
class BoundArchitecturalOperation:
    """PACC initialization or BF16 memory writeback outside the PIM op."""

    event_seq: int
    pc: int
    asid: int
    operation: str
    asm: str
    mb: int
    valid_rows: int
    register: str
    result_va: int | None
    result_host_va: int | None
    footprints: tuple[Footprint, ...]

    def to_json(self) -> dict:
        value = {
            "event": "ARCH_REG_OP",
            "event_seq": self.event_seq,
            "pc": self.pc,
            "pc_hex": hex(self.pc),
            "asid": self.asid,
            "operation": self.operation,
            "asm": self.asm,
            "mb": self.mb,
            "valid_rows": self.valid_rows,
            "register": self.register,
            "register_shape": "32 x FP32",
            "footprints": [fp.to_json() for fp in self.footprints],
        }
        if self.result_va is not None:
            value["result_va"] = self.result_va
            value["result_va_hex"] = hex(self.result_va)
        if self.result_host_va is not None:
            value["result_host_va"] = self.result_host_va
        return value


BoundEvent: TypeAlias = BoundOperation | BoundArchitecturalOperation


def allocate_runtime_buffers(
    problem: GemvProblem,
    hardware,
    *,
    weights: np.ndarray | None = None,
    vector: np.ndarray | None = None,
    result: np.ndarray | None = None,
    trace_only: bool = False,
) -> RuntimeBuffers:
    """Allocate selected weight layout and padded BF16 activation/result."""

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
    return RuntimeBuffers(stored, x_bits, y_bits)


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
        if (
            buffers.weights.problem.m != plan.problem.m
            or buffers.weights.problem.k != plan.problem.k
        ):
            raise ValueError("buffers do not match PIMPlan")
        if buffers.weights.hardware.weight_layout != plan.hardware.weight_layout:
            raise ValueError("buffer layout does not match PIMPlan")
        if address_mode == AddressMode.HOST and page_policy != PagePolicy.BASE_4K:
            raise ValueError(
                "host address mode only guarantees honest 4K replay; use replay mode "
                "for huge/mixed pages"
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
        self.allocations = {item.name: item for item in allocations}
        self.mapping_segments = create_mapping_segments(allocations, page_policy)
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
            operand,
            access,
            allocation.name,
            offset,
            va,
            host_va,
            length,
            pages,
            segment_index,
            pu_id,
            logical_row,
        )

    def iter_operations(self) -> Iterator[BoundOperation]:
        """Yield only the PIM instructions; every instruction uses one static PC."""

        hw = self.plan.hardware
        weights = self.allocations["weights"]
        vector = self.allocations["vector"]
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
            matrix_va = weights.va + matrix_offset
            vector_va = vector.va + vector_offset
            matrix_host = weights.host_va + matrix_offset
            vector_host = vector.host_va + vector_offset

            pu_lanes = tuple(
                PULane(
                    pu_id,
                    template.mb * hw.tile_m + pu_id,
                    matrix_va + pu_id * cfg.matrix_row_stride_bytes,
                    matrix_host + pu_id * cfg.matrix_row_stride_bytes,
                    matrix_offset + pu_id * cfg.matrix_row_stride_bytes,
                    hw.vector_tile_bytes,
                    cfg.valid_cols * 2,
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
            footprints = (
                *matrix_footprints,
                self._footprint(
                    "vector", "R", vector, vector_offset, hw.vector_tile_bytes
                ),
            )
            event_seq = template.mb * (self.plan.k_tiles + 2) + template.kb + 1
            asm = (
                f"pim.gemv.acc {PACC_REGISTER}, matrix={matrix_va:#x}, "
                f"vector={vector_va:#x}, cfg={template.cfg_id}"
            )
            yield BoundOperation(
                template.ordinal,
                event_seq,
                PIM_GEMV_PC,
                self.asid,
                "pim_gemv_acc_pacc",
                asm,
                template.cfg_id,
                PACC_REGISTER,
                PACC_REGISTER,
                template.mb,
                template.kb,
                template.kb == 0,
                template.kb == self.plan.k_tiles - 1,
                cfg.valid_rows,
                cfg.valid_cols,
                hw.weight_layout.value,
                cfg.matrix_row_stride_bytes,
                matrix_va,
                vector_va,
                matrix_host,
                vector_host,
                {
                    "matrix": {
                        "formula": matrix_formula,
                        "offset": matrix_offset,
                        "row_stride_bytes": cfg.matrix_row_stride_bytes,
                        "derived_lane_formula": (
                            "matrix_va + lane_id * matrix_row_stride_bytes"
                        ),
                    },
                    "vector": {"formula": "kb * 64", "offset": vector_offset},
                },
                tuple(footprints),
                pu_lanes,
            )

    def _arch_operation(self, mb: int, *, store: bool) -> BoundArchitecturalOperation:
        hw = self.plan.hardware
        result = self.allocations["result"]
        result_offset = mb * hw.result_tile_bytes
        valid_rows = min(hw.tile_m, self.plan.problem.m - mb * hw.tile_m)
        result_va = result.va + result_offset
        result_host_va = result.host_va + result_offset
        if store:
            event_seq = mb * (self.plan.k_tiles + 2) + self.plan.k_tiles + 1
            operation = "PACC_STORE_BF16"
            pc = PACC_STORE_PC
            footprints = (
                self._footprint(
                    "result", "W", result, result_offset, valid_rows * 2
                ),
            )
            asm = f"pacc.store.bf16 result={result_va:#x}, {PACC_REGISTER}"
        elif self.plan.problem.beta == 1.0:
            event_seq = mb * (self.plan.k_tiles + 2)
            operation = "PACC_LOAD_BF16"
            pc = PACC_LOAD_PC
            footprints = (
                self._footprint(
                    "result", "R", result, result_offset, valid_rows * 2
                ),
            )
            asm = f"pacc.load.bf16 {PACC_REGISTER}, result={result_va:#x}"
        else:
            event_seq = mb * (self.plan.k_tiles + 2)
            operation = "PACC_ZERO"
            pc = PACC_ZERO_PC
            footprints = ()
            asm = f"pacc.zero {PACC_REGISTER}"
            result_va = None
            result_host_va = None
        return BoundArchitecturalOperation(
            event_seq,
            pc,
            self.asid,
            operation,
            asm,
            mb,
            valid_rows,
            PACC_REGISTER,
            result_va,
            result_host_va,
            tuple(footprints),
        )

    def iter_events(self) -> Iterator[BoundEvent]:
        """Yield PACC init, PIM ops, and PACC store in architectural order."""

        operations = iter(self.iter_operations())
        for mb in range(self.plan.m_tiles):
            yield self._arch_operation(mb, store=False)
            for _ in range(self.plan.k_tiles):
                operation = next(operations)
                if operation.mb != mb:
                    raise RuntimeError("operation stream is not M-major")
                yield operation
            yield self._arch_operation(mb, store=True)

    def iter_arch_operations(self) -> Iterator[BoundArchitecturalOperation]:
        for event in self.iter_events():
            if isinstance(event, BoundArchitecturalOperation):
                yield event

    def execute_reference(self) -> np.ndarray:
        """Execute exact BF16-input, architectural-PACC, FP32-accumulate semantics."""

        hw = self.plan.hardware
        pacc0 = np.zeros(hw.pacc_lanes, dtype=np.float32)
        active_mb: int | None = None
        for event in self.iter_events():
            if isinstance(event, BoundArchitecturalOperation):
                if event.operation == "PACC_ZERO":
                    if active_mb is not None:
                        raise RuntimeError("PACC0 initialized before prior writeback")
                    pacc0.fill(0.0)
                    active_mb = event.mb
                elif event.operation == "PACC_LOAD_BF16":
                    if active_mb is not None:
                        raise RuntimeError("PACC0 loaded before prior writeback")
                    pacc0.fill(0.0)
                    y0 = event.mb * hw.tile_m
                    pacc0[: event.valid_rows] = bf16_to_fp32(
                        self.buffers.result[y0 : y0 + event.valid_rows]
                    )
                    active_mb = event.mb
                elif event.operation == "PACC_STORE_BF16":
                    if active_mb != event.mb:
                        raise RuntimeError("PACC0 writeback does not match active M tile")
                    y0 = event.mb * hw.tile_m
                    self.buffers.result[y0 : y0 + event.valid_rows] = fp32_to_bf16(
                        pacc0[: event.valid_rows]
                    )
                    active_mb = None
                continue

            if active_mb != event.mb:
                raise RuntimeError("PIM op has no matching architectural PACC0 state")
            tile = bf16_to_fp32(self.buffers.weights.tile(event.mb, event.kb))
            x0 = event.kb * hw.tile_k
            x_chunk = bf16_to_fp32(self.buffers.vector[x0 : x0 + hw.tile_k])
            pacc0[: event.valid_rows] += (
                tile[: event.valid_rows, : event.valid_cols]
                @ x_chunk[: event.valid_cols]
            )
            # This assignment is the functional model of architectural commit.
            pacc0 = pacc0.copy()

        if active_mb is not None:
            raise RuntimeError("PIMPlan ended before PACC0 writeback")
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
