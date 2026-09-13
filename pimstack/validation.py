"""Stage-one acceptance checks independent of the trace's derived annotations."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from .isa import TRACE_SCHEMA, SCRATCH_ZMM, expand_pim_addresses, hardware_view, zmm_pair
from .trace import TraceData, read_trace


def validate_trace(trace: TraceData | str | Path) -> dict:
    if not isinstance(trace, TraceData):
        trace = read_trace(trace)

    def require(ok: bool, message: str) -> None:
        if not ok:
            raise ValueError(message)

    require(trace.header["schema"] == TRACE_SCHEMA, "stage1 validation requires v8 trace")
    m, k = trace.plan["problem"]["m"], trace.plan["problem"]["k"]
    beta = trace.plan["problem"]["beta"]
    r = trace.plan["hardware"]["accumulator_pairs"]
    mt, kt = (m + 31) // 32, (k + 31) // 32
    ldm = mt * 32
    allocations = {item["allocation"]: item for item in trace.vm_maps}
    pt = trace.page_table
    writer: dict[str, int] = {}
    pim_index = 0
    stores = Counter()
    counts = Counter()
    fanout = Counter()
    total_read_y = total_write_y = 0
    digest = hashlib.sha256()
    expected_order = [(g, mb, kb - g * r, kb)
                      for g in range((kt + r - 1) // r)
                      for mb in range(mt)
                      for kb in range(g * r, min(kt, (g + 1) * r))]
    for n, ins in enumerate(trace.events):
        require(ins["event_seq"] == n, "event sequence reordered or missing")
        require(ins["rob_entries"] == 1, "one emitted instruction must be one macroinstruction")
        src, dst = ins["source_registers"], ins["destination_registers"]
        require(len(set(dst)) == len(dst), "duplicate destination")
        require(all(reg.startswith("zmm") and 0 <= int(reg[3:]) < 32 for reg in src + dst), "non-ZMM data register")
        require(all(reg in writer for reg in src), "read before register initialization")
        expected_deps = [{"register": reg, "predecessor_event_seq": writer[reg], "kind": "true-RAW"} for reg in src]
        require(ins["register_dependencies"] == expected_deps, "incorrect RAW source version")
        counts[ins["operation"]] += 1
        lo, hi = zmm_pair(ins["slot"])
        expected_segments = []
        if ins["event"] == "PIM_OP":
            require(pim_index < len(expected_order), "excess PIM instructions")
            require((ins["group"], ins["mb"], ins["slot"], ins["kb"]) == expected_order[pim_index], "wrong lowering order")
            require(ins["seq"] == pim_index, "PIM sequence mismatch")
            require(src == dst == [lo, hi], "PIM must read and write one ZMM pair")
            require(ins["pc"] == 0x401000 + ins["slot"] * 8, "PC/slot mismatch")
            require(ins["valid_m"] == min(32, m - ins["mb"] * 32), "M tail mismatch")
            require(ins["valid_outputs"] == min(32, k - ins["kb"] * 32), "K tail mismatch")
            require(ins["matrix_column_stride_bytes"] == ldm * 2, "LDM mismatch")
            expected_matrix = allocations["matrix"]["va_base"] + (ins["kb"] * 32 * ldm + ins["mb"] * 32) * 2
            require(ins["matrix_va"] == expected_matrix, "matrix base equation mismatch")
            require(ins["vector_va"] == allocations["vector"]["va_base"] + ins["mb"] * 64, "vector equation mismatch")
            require("result_va" not in ins, "PIM must not have a result memory operand")
            view = hardware_view(ins)
            require(not {"mb", "kb", "group", "footprints", "pages", "matrix_host_va"}.intersection(view), "ground-truth leakage")
            expected_segments = expand_pim_addresses(view)
            pim_index += 1
        elif ins["operation"] == "VXORPS":
            require(not src and len(dst) == 1 and dst[0] in (lo, hi), "zero idiom dependency mismatch")
        elif ins["operation"] == "VPMOVZXWD":
            require(not src and len(dst) == 1 and dst[0] in (lo, hi), "BF16 load destination mismatch")
            half = 0 if dst[0] == lo else 1
            lanes = max(0, min(16, k - ins["kb"] * 32 - half * 16))
            require(ins["valid_lanes"] == lanes and ins["mask_value"] == (1 << lanes) - 1, "BF16 load mask mismatch")
            if lanes:
                va = allocations["result"]["va_base"] + ins["kb"] * 64 + half * 32
                expected_segments = [{"operand": "result", "access": "R", "va": va, "length": lanes * 2}]
        elif ins["operation"] == "VPSLLD":
            require(src == dst and len(dst) == 1 and dst[0] in (lo, hi), "BF16 expansion dependency mismatch")
        elif ins["operation"] == "VCVTNE2PS2BF16":
            require(src == [hi, lo] and dst == [SCRATCH_ZMM], "FP32/BF16 lane order is wrong")
        elif ins["operation"] == "VMOVDQU16":
            require(src == [SCRATCH_ZMM] and not dst, "store register mismatch")
            require(ins["mask_value"] == (1 << ins["valid_outputs"]) - 1, "tail store mask mismatch")
            va = allocations["result"]["va_base"] + ins["kb"] * 64
            expected_segments = [{"operand": "result", "access": "W", "va": va, "length": min(32, k - ins["kb"] * 32) * 2}]
            stores[ins["kb"]] += 1
        else:
            raise ValueError("unexpected operation in v8 compute slice")
        fields = ("operand", "access", "va", "length")
        require([{f: x[f] for f in fields} for x in ins["footprints"]] ==
                [{f: x[f] for f in fields} for x in expected_segments], "derived footprint mismatch")
        unique_pages = set()
        for fp in ins["footprints"]:
            alloc = allocations[fp["allocation"]]
            require(alloc["va_base"] <= fp["va"] and fp["va"] + fp["length"] <= alloc["va_base"] + alloc["length"], "access beyond allocation")
            # Reconstruct intersections one byte at a page boundary, rather
            # than trusting the trace's annotated list or its VPN count.
            cursor, end, pieces = fp["va"], fp["va"] + fp["length"], []
            while cursor < end:
                pte = pt.translate(cursor)
                stop = min(end, pte.va_base + pte.page_size)
                pieces.append((pte.va_base, pte.page_size, cursor - pte.va_base, stop - cursor))
                unique_pages.add((ins["asid"], pte.va_base, pte.page_size))
                cursor = stop
            require(pieces == [(p["va_base"], p["page_size"], p["page_offset"], p["bytes"]) for p in fp["pages"]], "page intersection mismatch")
            if fp["operand"] == "result":
                total_read_y += fp["length"] if fp["access"] == "R" else 0
                total_write_y += fp["length"] if fp["access"] == "W" else 0
        if ins["event"] == "PIM_OP":
            fanout[len(unique_pages)] += 1
            digest.update(json.dumps([ins["pc"], ins["matrix_va"], ins["vector_va"], expected_segments], sort_keys=True).encode())
        for reg in dst:
            writer[reg] = n
    require(pim_index == mt * kt, "PIM count mismatch")
    require(stores == Counter({kb: 1 for kb in range(kt)}), "each output block must be stored once")
    require(total_write_y == k * 2, "output byte coverage mismatch")
    require(total_read_y == (k * 2 if beta else 0), "beta input coverage mismatch")
    require(len(trace.events) == mt * kt + kt * (6 if beta else 4), "compute-slice instruction count mismatch")
    return {"status": "passed", "m": m, "k": k, "beta": beta, "accumulator_pairs": r,
            "page_policy": trace.header["page_policy"], "pim_instructions": pim_index,
            "compute_slice_instructions": len(trace.events), "operation_counts": dict(counts),
            "pim_unique_page_fanout": {str(key): value for key, value in sorted(fanout.items())},
            "result_read_bytes": total_read_y, "result_write_bytes": total_write_y,
            "address_stream_sha256": digest.hexdigest()}
