"""V8 compute-slice lowering: logical accumulators are pairs of x86 ZMMs.

This is an executable functional specification, NOT an x86 binary or a full
CPU trace. GPR address generation, loop branches and mask/config setup are
explicit external inputs until the native-marker tracing stage.
"""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Iterator

import numpy as np

from .bf16 import bf16_to_fp32, fp32_to_bf16

if TYPE_CHECKING:
    from .runtime import PIMRuntime

TRACE_SCHEMA = "pim-vmm-trace-v8"
SCRATCH_ZMM = "zmm30"
MAX_ACCUMULATOR_PAIRS = 15  # zmm0..29; zmm30 reserved for final conversion.


def zmm_pair(slot: int) -> tuple[str, str]:
    if not 0 <= slot < MAX_ACCUMULATOR_PAIRS:
        raise ValueError("accumulator slot must be 0..14; zmm30 is reserved")
    return f"zmm{2 * slot}", f"zmm{2 * slot + 1}"


def expand_pim_addresses(instruction: dict) -> list[dict]:
    """Demand expansion uses only instruction operands, never ground truth.

    Tail M lanes are compute-masked but the padded vector/column transfer
    remains 64B. Invalid K columns cause NO memory access.
    """
    m = int(instruction["valid_m"])
    k = int(instruction["valid_outputs"])
    stride = int(instruction["matrix_column_stride_bytes"])
    if not (1 <= m <= 32 and 1 <= k <= 32 and stride >= 64 and stride % 64 == 0):
        raise ValueError("invalid fixed-tile PIM configuration")
    return [
        {"operand": "matrix", "access": "R", "va": int(instruction["matrix_va"]) + j * stride,
         "length": 64, "segment_index": j}
        for j in range(k)
    ] + [{"operand": "vector", "access": "R", "va": int(instruction["vector_va"]), "length": 64}]


def hardware_view(instruction: dict) -> dict:
    """No mb/kb/group, host pointers, mapped page size, PA or future records."""
    keys = ("operation", "pc", "asid", "cfg_id", "valid_m", "valid_outputs",
            "matrix_column_stride_bytes", "matrix_va", "vector_va",
            "source_registers", "destination_registers")
    return {key: deepcopy(instruction[key]) for key in keys}


def _result_footprint(runtime: PIMRuntime, va: int, length: int, access: str) -> list[dict]:
    if not length:
        return []
    allocation = runtime.allocations["result"]
    return [runtime._footprint("result", access, allocation, va - allocation.va, length).to_json()]


def instruction_records(runtime: PIMRuntime) -> Iterator[dict]:
    """Expand logical init/store operations; preserve one PIM macroinstruction.

    RAW producer IDs track *each* ZMM. WAR/WAW are ordinary renameable hazards;
    they are not mislabelled as reduction dependencies. A simulator must keep
    physical source versions alive across reuse of the scratch/output pair.
    """
    last_writer: dict[str, int] = {}
    seq = 0

    def emit(record: dict) -> dict:
        nonlocal seq
        record["event_seq"] = seq
        record["rob_entries"] = 1
        deps = []
        for reg in record["source_registers"]:
            if reg not in last_writer:
                raise ValueError(f"read of uninitialized register {reg}")
            deps.append({"register": reg, "predecessor_event_seq": last_writer[reg], "kind": "true-RAW"})
        record["register_dependencies"] = deps
        record["logical_accumulator"] = f"acc{record['slot']}"
        for reg in record["destination_registers"]:
            last_writer[reg] = seq
        record["pc_hex"] = hex(record["pc"])
        seq += 1
        return record

    for logical in runtime.iter_events():
        old = logical.to_json()
        slot = old["slot"]
        lo, hi = zmm_pair(slot)
        common = {key: old[key] for key in ("asid", "group", "slot", "kb", "valid_outputs")}
        common["logical_event_seq"] = old["event_seq"]

        def cpu(op: str, offset: int, src: list[str], dst: list[str], asm: str, **extra) -> dict:
            return {**common, "event": "CPU_OP", "operation": op,
                    "pc": 0x410000 + slot * 0x80 + offset,
                    "source_registers": src, "destination_registers": dst,
                    "asm": asm, "footprints": [], **extra}

        if old["event"] == "PIM_OP":
            record = {**old, **common}
            for name in ("destination_register", "source_accumulator_register", "register_result",
                         "register_dependencies", "address_derivation"):
                record.pop(name, None)
            record.update(
                source_registers=[lo, hi], destination_registers=[lo, hi],
                address_source_registers=["r8", "r9", "r10"],
                address_inputs={"r8": old["matrix_va"], "r9": old["vector_va"],
                                "r10": old["matrix_column_stride_bytes"]},
                config_source="explicit per-record configuration; setup omitted from compute slice",
                asm=f"pim.vmm.acc {lo}:{hi}, r8, r9, r10, cfg={old['cfg_id']}",
                register_result={"registers": [lo, hi], "lanes": 32, "dtype": "fp32", "bytes": 128,
                                 "low_lanes": [0, 16], "high_lanes": [16, 32],
                                 "retirement": "both destinations retire with one PIM instruction"},
                translation_contract={"expand_from_base_and_stride": True,
                                      "all_translations_before_execution": True,
                                      "address_preparation_can_precede_accumulator_readiness": True},
            )
            record["dynamic_instance"]["note"] = "PC identifies an unrolled ZMM pair slot, not a tile"
            yield emit(record)
        elif old["operation"] == "PACC_ZERO":
            for half, reg in enumerate((lo, hi)):
                # Zero idiom does not depend on the previous value of reg.
                yield emit(cpu("VXORPS", half * 8, [], [reg], f"vxorps {reg}, {reg}, {reg}"))
        elif old["operation"] == "PACC_LOAD_BF16":
            for half, reg in enumerate((lo, hi)):
                count = min(16, max(0, old["valid_outputs"] - half * 16))
                va = old["result_va"] + half * 32
                mask = (1 << count) - 1
                # BF16 -> FP32 is bit expansion: zero extend u16, shift left 16.
                yield emit(cpu("VPMOVZXWD", 0x10 + half * 16, [], [reg],
                               f"vpmovzxwd {reg}{{k1}}{{z}}, [{va:#x}]",
                               mask_value=mask, mask_setup="external", valid_lanes=count,
                               result_va=va if count else None,
                               footprints=_result_footprint(runtime, va, count * 2, "R")))
                yield emit(cpu("VPSLLD", 0x18 + half * 16, [reg], [reg],
                               f"vpslld {reg}, {reg}, 16"))
        elif old["operation"] == "PACC_STORE_BF16":
            # Intel syntax: src2 feeds LOW BF16 lanes, src1 feeds HIGH lanes.
            yield emit(cpu("VCVTNE2PS2BF16", 0x40, [hi, lo], [SCRATCH_ZMM],
                           f"vcvtne2ps2bf16 {SCRATCH_ZMM}, {hi}, {lo}"))
            yield emit(cpu("VMOVDQU16", 0x48, [SCRATCH_ZMM], [],
                           f"vmovdqu16 [{old['result_va']:#x}]{{k1}}, {SCRATCH_ZMM}",
                           mask_value=(1 << old["valid_outputs"]) - 1, mask_setup="external",
                           result_va=old["result_va"], footprints=old["footprints"]))
        else:
            raise ValueError(f"unsupported logical event {old['operation']}")


def cvtne2ps_bf16(values: np.ndarray) -> np.ndarray:
    """Intel RNE conversion: FP32 denormals are treated as signed zero."""
    values = np.array(values, dtype=np.float32, copy=True)
    bits = values.view(np.uint32)
    tiny = (bits & np.uint32(0x7f800000)) == 0
    bits[tiny] &= np.uint32(0x80000000)
    return fp32_to_bf16(values)


def execute_instruction_reference(runtime: PIMRuntime, records: list[dict] | None = None) -> np.ndarray:
    """Execute real 64B ZMM state, gathering A and x from record VAs.

    No mb/kb indices or annotated footprints are used for PIM arithmetic.
    Reduction order is the existing tile-dot then FP32-add contract. It is
    not claimed bit-identical to an undocumented AiM reduction tree.
    """
    regs: dict[str, np.ndarray] = {}
    matrix = runtime.buffers.matrix.data.ravel(order="F")
    output = runtime.buffers.result.copy()

    def read(va: int, length: int) -> np.ndarray:
        for name, array in (("matrix", matrix), ("vector", runtime.buffers.vector), ("result", output)):
            allocation = runtime.allocations[name]
            offset = va - allocation.va
            if 0 <= offset and offset + length <= allocation.length and offset % 2 == 0:
                return array[offset // 2:(offset + length) // 2]
        raise ValueError("reference access outside allocation")

    for ins in records if records is not None else instruction_records(runtime):
        op = ins["operation"]
        src, dst = ins["source_registers"], ins["destination_registers"]
        if op == "VXORPS":
            regs[dst[0]] = np.zeros(16, dtype=np.uint32)
        elif op == "VPMOVZXWD":
            value = np.zeros(16, dtype=np.uint32)
            if ins["valid_lanes"]:
                value[:ins["valid_lanes"]] = read(ins["result_va"], ins["valid_lanes"] * 2)
            regs[dst[0]] = value
        elif op == "VPSLLD":
            regs[dst[0]] = regs[src[0]] << np.uint32(16)
        elif op == "PIM_VMM_ACC":
            segments = expand_pim_addresses(hardware_view(ins))
            x = bf16_to_fp32(read(segments[-1]["va"], 64))[:ins["valid_m"]]
            a = np.column_stack([bf16_to_fp32(read(seg["va"], 64))[:ins["valid_m"]]
                                 for seg in segments[:-1]])
            acc = np.concatenate([regs[r].view(np.float32) for r in src])
            acc[:ins["valid_outputs"]] += x @ a
            regs[dst[0]] = acc[:16].copy().view(np.uint32)
            regs[dst[1]] = acc[16:].copy().view(np.uint32)
        elif op == "VCVTNE2PS2BF16":
            # Source order is intentionally the reverse of output lane order.
            values = np.concatenate([regs[src[1]].view(np.float32), regs[src[0]].view(np.float32)])
            regs[dst[0]] = cvtne2ps_bf16(values).view(np.uint32)
        elif op == "VMOVDQU16":
            n = ins["valid_outputs"]
            target = read(ins["result_va"], n * 2)
            target[:] = regs[src[0]].view(np.uint16)[:n]
        else:
            raise ValueError(f"unsupported operation {op}")
        if any(value.nbytes != 64 for value in regs.values()):
            raise AssertionError("each architectural ZMM must remain exactly 64 bytes")
    return bf16_to_fp32(output[:runtime.plan.problem.k])
