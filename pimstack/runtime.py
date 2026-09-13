"""Bind logical compiler accumulator blocks to buffers, VAs and footprints.

The PACC-named objects in this module are legacy compiler IR, not the public
architectural ISA. pimstack.isa.instruction_records lowers them to ZMM pairs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, TypeAlias

import numpy as np

from .bf16 import bf16_to_fp32, fp32_to_bf16
from .model import AddressMode, GemvProblem, PagePolicy
from .plan import (
    PIMPlan,
    OpTemplate,
    pacc_load_pc,
    pacc_register,
    pacc_store_pc,
    pacc_zero_pc,
    pim_vmm_pc,
)
from .storage import (
    MatrixStorage,
    aligned_array,
    allocate_column_major_matrix,
    store_column_major_matrix,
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
    matrix: MatrixStorage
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
    logical_column: int | None = None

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
        if self.logical_column is not None:
            value["logical_column"] = self.logical_column
        return value


@dataclass(frozen=True)
class PUColumn:
    """One PU-owned contiguous column of the current 32x32 matrix tile."""

    pu_id: int
    logical_output_column: int
    matrix_va: int
    matrix_host_va: int
    allocation_offset: int
    transfer_bytes: int
    valid_bytes: int


@dataclass(frozen=True)
class BoundOperation:
    """One logical PIM operation, before allocation to a ZMM register pair."""

    seq: int
    event_seq: int
    pc: int
    asid: int
    asm_id: str
    asm: str
    cfg_id: int
    destination_register: str
    source_accumulator_register: str
    group: int
    slot: int
    mb: int
    kb: int
    first_m_tile: bool
    last_m_tile: bool
    valid_m: int
    valid_outputs: int
    matrix_layout: str
    matrix_column_stride_bytes: int
    matrix_va: int
    vector_va: int
    matrix_host_va: int
    vector_host_va: int
    raw_predecessor_event_seq: int
    active_slots_in_group: int
    address_derivation: dict
    footprints: tuple[Footprint, ...]
    pu_columns: tuple[PUColumn, ...]

    def to_json(self) -> dict:
        return {
            "event": "PIM_OP",
            "operation": "PIM_VMM_ACC",
            "seq": self.seq,
            "event_seq": self.event_seq,
            "pc": self.pc,
            "pc_hex": hex(self.pc),
            "static_site_id": f"pim_vmm_acc_slot_{self.slot}",
            "dynamic_instance": {
                "group": self.group,
                "slot": self.slot,
                "mb": self.mb,
                "kb": self.kb,
                "note": "PC identifies an unrolled PACC slot, not a matrix tile",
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
                "semantics": (
                    "PACC[j] <- PACC[j] + sum_i x[i] * A[i,j]"
                ),
            },
            "group": self.group,
            "slot": self.slot,
            "mb": self.mb,
            "kb": self.kb,
            "first_m_tile": self.first_m_tile,
            "last_m_tile": self.last_m_tile,
            "valid_m": self.valid_m,
            "valid_outputs": self.valid_outputs,
            "matrix_layout": self.matrix_layout,
            "matrix_column_stride_bytes": self.matrix_column_stride_bytes,
            "matrix_va": self.matrix_va,
            "matrix_va_hex": hex(self.matrix_va),
            "vector_va": self.vector_va,
            "vector_va_hex": hex(self.vector_va),
            "matrix_host_va": self.matrix_host_va,
            "vector_host_va": self.vector_host_va,
            "register_dependencies": {
                "kind": "true-RAW",
                "register": self.destination_register,
                "predecessor_event_seq": self.raw_predecessor_event_seq,
                "independent_slots_same_mb": [
                    slot
                    for slot in range(self.active_slots_in_group)
                    if slot != self.slot
                ],
            },
            "address_derivation": self.address_derivation,
            "footprints": [fp.to_json() for fp in self.footprints],
            "matrix_column_mapping": {
                "active_pus": len(self.pu_columns),
                "logical_output_column_base": self.kb * 32,
                "column_va_formula": (
                    "matrix_va + pu_id * matrix_column_stride_bytes"
                ),
                "matrix_column_stride_bytes": self.matrix_column_stride_bytes,
                "transfer_bytes_per_pu": 64,
                "valid_bytes_per_pu": self.valid_m * 2,
            },
        }


@dataclass(frozen=True)
class BoundArchitecturalOperation:
    """Legacy logical init/store; expanded into CPU events by the v8 lowerer."""

    event_seq: int
    pc: int
    asid: int
    operation: str
    asm: str
    group: int
    slot: int
    kb: int
    valid_outputs: int
    register: str
    result_va: int | None
    result_host_va: int | None
    raw_predecessor_event_seq: int | None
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
            "group": self.group,
            "slot": self.slot,
            "kb": self.kb,
            "valid_outputs": self.valid_outputs,
            "register": self.register,
            "register_shape": "32 x FP32",
            "footprints": [fp.to_json() for fp in self.footprints],
        }
        if self.result_va is not None:
            value["result_va"] = self.result_va
            value["result_va_hex"] = hex(self.result_va)
        if self.result_host_va is not None:
            value["result_host_va"] = self.result_host_va
        if self.raw_predecessor_event_seq is not None:
            value["register_dependencies"] = {
                "kind": "true-RAW",
                "register": self.register,
                "predecessor_event_seq": self.raw_predecessor_event_seq,
            }
        return value


BoundEvent: TypeAlias = BoundOperation | BoundArchitecturalOperation


def allocate_runtime_buffers(
    problem: GemvProblem,
    hardware,
    *,
    matrix: np.ndarray | None = None,
    vector: np.ndarray | None = None,
    result: np.ndarray | None = None,
    trace_only: bool = False,
) -> RuntimeBuffers:
    """Allocate column-major matrix plus padded BF16 input and result vectors."""

    if matrix is None:
        stored = allocate_column_major_matrix(problem, hardware, zero=not trace_only)
    else:
        stored = store_column_major_matrix(
            matrix, hardware, alpha=problem.alpha, beta=problem.beta
        )
        if stored.problem.m != problem.m or stored.problem.k != problem.k:
            raise ValueError("matrix shape does not match problem")

    padded_m = stored.m_tiles * hardware.tile_m
    padded_k = stored.k_tiles * hardware.tile_k
    x_bits = aligned_array(padded_m, np.uint16, zero=True)
    y_bits = aligned_array(padded_k, np.uint16, zero=True)
    if vector is not None:
        source = np.asarray(vector, dtype=np.float32).reshape(-1)
        if source.size != problem.m:
            raise ValueError("vector length must equal M")
        x_bits[: problem.m] = fp32_to_bf16(source)
    if result is not None:
        source = np.asarray(result, dtype=np.float32).reshape(-1)
        if source.size != problem.k:
            raise ValueError("result length must equal K")
        y_bits[: problem.k] = fp32_to_bf16(source)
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
            buffers.matrix.problem.m != plan.problem.m
            or buffers.matrix.problem.k != plan.problem.k
        ):
            raise ValueError("buffers do not match PIMPlan")
        if buffers.matrix.hardware.matrix_layout != plan.hardware.matrix_layout:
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
            ("matrix", buffers.matrix.host_va, buffers.matrix.nbytes),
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
        logical_column: int | None = None,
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
            logical_column,
        )

    def _bind_operation(
        self,
        template: OpTemplate,
        event_seq: int,
        *,
        raw_predecessor_event_seq: int,
        active_slots_in_group: int,
    ) -> BoundOperation:
        hw = self.plan.hardware
        matrix = self.allocations["matrix"]
        vector = self.allocations["vector"]
        storage = self.buffers.matrix
        cfg = self.plan.configs[template.cfg_id]
        matrix_offset = (
            template.kb * hw.tile_k * storage.ldm_elements
            + template.mb * hw.tile_m
        ) * 2
        vector_offset = template.mb * hw.vector_tile_bytes
        matrix_va = matrix.va + matrix_offset
        vector_va = vector.va + vector_offset
        matrix_host = matrix.host_va + matrix_offset
        vector_host = vector.host_va + vector_offset
        register = pacc_register(template.slot)

        pu_columns = tuple(
            PUColumn(
                pu_id,
                template.kb * hw.tile_k + pu_id,
                matrix_va + pu_id * cfg.matrix_column_stride_bytes,
                matrix_host + pu_id * cfg.matrix_column_stride_bytes,
                matrix_offset + pu_id * cfg.matrix_column_stride_bytes,
                hw.vector_tile_bytes,
                cfg.valid_m * 2,
            )
            for pu_id in range(cfg.valid_outputs)
        )
        matrix_footprints = [
            self._footprint(
                "matrix",
                "R",
                matrix,
                column.allocation_offset,
                column.transfer_bytes,
                segment_index=column.pu_id,
                pu_id=column.pu_id,
                logical_column=column.logical_output_column,
            )
            for column in pu_columns
        ]
        footprints = (
            *matrix_footprints,
            self._footprint(
                "vector", "R", vector, vector_offset, hw.vector_tile_bytes
            ),
        )
        asm = (
            f"pim.vmm.acc {register}, vector={vector_va:#x}, "
            f"matrix={matrix_va:#x}, cfg={template.cfg_id}"
        )
        return BoundOperation(
            template.ordinal,
            event_seq,
            pim_vmm_pc(template.slot),
            self.asid,
            f"pim_vmm_acc_slot_{template.slot}",
            asm,
            template.cfg_id,
            register,
            register,
            template.group,
            template.slot,
            template.mb,
            template.kb,
            template.mb == 0,
            template.mb == self.plan.m_tiles - 1,
            cfg.valid_m,
            cfg.valid_outputs,
            hw.matrix_layout.value,
            cfg.matrix_column_stride_bytes,
            matrix_va,
            vector_va,
            matrix_host,
            vector_host,
            raw_predecessor_event_seq,
            active_slots_in_group,
            {
                "matrix": {
                    "formula": "((kb * 32) * ldm_elements + mb * 32) * 2",
                    "offset": matrix_offset,
                    "column_stride_bytes": cfg.matrix_column_stride_bytes,
                    "derived_pu_formula": (
                        "matrix_va + pu_id * matrix_column_stride_bytes"
                    ),
                },
                "vector": {"formula": "mb * 64", "offset": vector_offset},
                "result": {
                    "note": "no result VA on PIM op; updated value commits to architectural PACC"
                },
            },
            tuple(footprints),
            pu_columns,
        )

    def _arch_operation(
        self,
        group: int,
        slot: int,
        kb: int,
        *,
        store: bool,
        event_seq: int,
        raw_predecessor_event_seq: int | None = None,
    ) -> BoundArchitecturalOperation:
        hw = self.plan.hardware
        result = self.allocations["result"]
        result_offset = kb * hw.result_tile_bytes
        valid_outputs = min(hw.tile_k, self.plan.problem.k - kb * hw.tile_k)
        register = pacc_register(slot)
        result_va = result.va + result_offset
        result_host_va = result.host_va + result_offset
        if store:
            operation = "PACC_STORE_BF16"
            pc = pacc_store_pc(slot)
            footprints = (
                self._footprint(
                    "result", "W", result, result_offset, valid_outputs * 2
                ),
            )
            asm = f"pacc.store.bf16 result={result_va:#x}, {register}"
        elif self.plan.problem.beta == 1.0:
            operation = "PACC_LOAD_BF16"
            pc = pacc_load_pc(slot)
            footprints = (
                self._footprint(
                    "result", "R", result, result_offset, valid_outputs * 2
                ),
            )
            asm = f"pacc.load.bf16 {register}, result={result_va:#x}"
        else:
            operation = "PACC_ZERO"
            pc = pacc_zero_pc(slot)
            footprints = ()
            asm = f"pacc.zero {register}"
            result_va = None
            result_host_va = None
        return BoundArchitecturalOperation(
            event_seq,
            pc,
            self.asid,
            operation,
            asm,
            group,
            slot,
            kb,
            valid_outputs,
            register,
            result_va,
            result_host_va,
            raw_predecessor_event_seq,
            tuple(footprints),
        )

    def iter_events(self) -> Iterator[BoundEvent]:
        """Yield compiler IR; use isa.instruction_records for architectural events."""

        templates = iter(self.plan.operations)
        event_seq = 0
        for group in range(self.plan.k_groups):
            kbs = self.plan.group_kbs(group)
            active_slots = len(kbs)
            for slot, kb in enumerate(kbs):
                yield self._arch_operation(
                    group, slot, kb, store=False, event_seq=event_seq
                )
                event_seq += 1
            for mb in range(self.plan.m_tiles):
                for slot, kb in enumerate(kbs):
                    template = next(templates)
                    if (template.group, template.slot, template.mb, template.kb) != (
                        group,
                        slot,
                        mb,
                        kb,
                    ):
                        raise RuntimeError("operation stream violates blocked order")
                    # Init events and every M row of PIM events use the same
                    # slot order, so the prior producer of this PACC is one
                    # active-group width earlier in the event stream.
                    predecessor = event_seq - active_slots
                    yield self._bind_operation(
                        template,
                        event_seq,
                        raw_predecessor_event_seq=predecessor,
                        active_slots_in_group=active_slots,
                    )
                    event_seq += 1
            for slot, kb in enumerate(kbs):
                yield self._arch_operation(
                    group,
                    slot,
                    kb,
                    store=True,
                    event_seq=event_seq,
                    raw_predecessor_event_seq=event_seq - active_slots,
                )
                event_seq += 1

    def iter_operations(self) -> Iterator[BoundOperation]:
        for event in self.iter_events():
            if isinstance(event, BoundOperation):
                yield event

    def iter_arch_operations(self) -> Iterator[BoundArchitecturalOperation]:
        for event in self.iter_events():
            if isinstance(event, BoundArchitecturalOperation):
                yield event

    def execute_reference(self) -> np.ndarray:
        """Execute exact BF16-input, FP32-PACC vector-matrix semantics."""

        hw = self.plan.hardware
        pacc = [np.zeros(hw.pacc_lanes, dtype=np.float32) for _ in range(hw.pacc_registers)]
        active_kb: list[int | None] = [None] * hw.pacc_registers
        for event in self.iter_events():
            if isinstance(event, BoundArchitecturalOperation):
                slot = event.slot
                if event.operation == "PACC_ZERO":
                    if active_kb[slot] is not None:
                        raise RuntimeError("PACC initialized before prior writeback")
                    pacc[slot].fill(0.0)
                    active_kb[slot] = event.kb
                elif event.operation == "PACC_LOAD_BF16":
                    if active_kb[slot] is not None:
                        raise RuntimeError("PACC loaded before prior writeback")
                    pacc[slot].fill(0.0)
                    k0 = event.kb * hw.tile_k
                    pacc[slot][: event.valid_outputs] = bf16_to_fp32(
                        self.buffers.result[k0 : k0 + event.valid_outputs]
                    )
                    active_kb[slot] = event.kb
                elif event.operation == "PACC_STORE_BF16":
                    if active_kb[slot] != event.kb:
                        raise RuntimeError("PACC writeback does not match active K tile")
                    k0 = event.kb * hw.tile_k
                    self.buffers.result[k0 : k0 + event.valid_outputs] = fp32_to_bf16(
                        pacc[slot][: event.valid_outputs]
                    )
                    active_kb[slot] = None
                continue

            if active_kb[event.slot] != event.kb:
                raise RuntimeError("PIM op has no matching architectural PACC state")
            tile = bf16_to_fp32(self.buffers.matrix.tile(event.mb, event.kb))
            m0 = event.mb * hw.tile_m
            x = bf16_to_fp32(self.buffers.vector[m0 : m0 + hw.tile_m])
            pacc[event.slot][: event.valid_outputs] += (
                x[: event.valid_m] @ tile[: event.valid_m, : event.valid_outputs]
            )
            pacc[event.slot] = pacc[event.slot].copy()

        if any(item is not None for item in active_kb):
            raise RuntimeError("PIMPlan ended before PACC writeback")
        return bf16_to_fp32(self.buffers.result[: self.plan.problem.k]).copy()


def dense_reference_from_storage(buffers: RuntimeBuffers) -> np.ndarray:
    """K-blocked reference with the same BF16 inputs and FP32 accumulation."""

    stored = buffers.matrix
    hw = stored.hardware
    problem = stored.problem
    output = np.zeros(problem.k, dtype=np.float32)
    if problem.beta == 1.0:
        output[:] = bf16_to_fp32(buffers.result[: problem.k])
    for kb in range(stored.k_tiles):
        k0 = kb * hw.tile_k
        valid_outputs = min(hw.tile_k, problem.k - k0)
        partial = output[k0 : k0 + valid_outputs]
        for mb in range(stored.m_tiles):
            m0 = mb * hw.tile_m
            valid_m = min(hw.tile_m, problem.m - m0)
            tile = bf16_to_fp32(stored.tile(mb, kb))
            x = bf16_to_fp32(buffers.vector[m0 : m0 + valid_m])
            partial += x @ tile[:valid_m, :valid_outputs]
        output[k0 : k0 + valid_outputs] = partial
    return bf16_to_fp32(fp32_to_bf16(output))
