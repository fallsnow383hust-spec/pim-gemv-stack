"""V8 address/PC reports. Counts refer to a compute slice, never full CPU IPC."""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from .isa import instruction_records
from .runtime import PIMRuntime


def _delta_histogram(values: list[int]) -> dict[str, int]:
    return {str(d): n for d, n in sorted(Counter(b - a for a, b in zip(values, values[1:])).items())}


def analyze_runtime(runtime: PIMRuntime, *, examples: int = 32) -> dict:
    plan = runtime.plan
    counts = Counter()
    pc_counts = Counter()
    stats = {name: {"segments": 0, "bytes": 0, "page_references": 0,
                    "access_kinds": Counter(), "pages": set(), "lines": set(), "fanout": Counter(),
                    "instructions_touching_operand": 0} for name in ("matrix", "vector", "result")}
    bases = defaultdict(list)
    streams = defaultdict(list)
    fanout = Counter()
    edges, samples = [], []
    for ins in instruction_records(runtime):
        counts[ins["operation"]] += 1
        pc_counts[hex(ins["pc"])] += 1
        event_pages = defaultdict(set)
        for fp in ins["footprints"]:
            name = fp["operand"]
            item = stats[name]
            item["segments"] += 1
            item["bytes"] += fp["length"]
            item["access_kinds"][fp["access"]] += 1
            item["page_references"] += len(fp["pages"])
            pages = {(p["va_base"], p["page_size"]) for p in fp["pages"]}
            item["pages"].update(pages)
            item["lines"].update(range(fp["va"] // 64, (fp["va"] + fp["length"] - 1) // 64 + 1))
            event_pages[name].update(pages)
            streams[(ins["pc"], name)].append(fp["va"])
        for name, pages in event_pages.items():
            stats[name]["instructions_touching_operand"] += 1
            stats[name]["fanout"][len(pages)] += 1
        if ins["event"] == "PIM_OP":
            bases["matrix"].append(ins["matrix_va"])
            bases["vector"].append(ins["vector_va"])
            fanout[len(set().union(*event_pages.values()))] += 1
        for dep in ins["register_dependencies"]:
            edges.append({"from_event_seq": dep["predecessor_event_seq"], "to_event_seq": ins["event_seq"],
                          "register": dep["register"], "kind": "true-RAW"})
        if len(samples) < examples:
            samples.append({key: ins.get(key) for key in ("event_seq", "seq", "pc_hex", "asm", "group", "slot", "mb", "kb", "register_dependencies")})
    for item in stats.values():
        item["unique_pages"] = len(item.pop("pages"))
        item["unique_cache_lines"] = len(item.pop("lines"))
        item["access_kinds"] = dict(item["access_kinds"])
        item["unique_pages_per_instruction_histogram"] = {str(n): count for n, count in sorted(item.pop("fanout").items())}
    manifest = plan.manifest()
    return {
        "schema": "pim-vmm-explain-v8", "operation": manifest["operation"],
        "scope": manifest["trace_scope"], "problem": manifest["problem"],
        "layout": {"variant": "column-major", "ldm_elements": runtime.buffers.matrix.ldm_elements,
                   "packing": False, "physical_dram_mapping": "unmodelled"},
        "register_contract": manifest["register_semantics"],
        "lowering": {"pim_instructions": plan.instruction_count,
                     "compute_slice_instructions": plan.architectural_instruction_count,
                     "m_tiles": plan.m_tiles, "k_tiles": plan.k_tiles, "k_groups": plan.k_groups,
                     "accumulator_pairs": plan.hardware.pacc_registers, "order": plan.tile_order.value,
                     "pc_model": manifest["pc_model"], "event_counts": dict(counts),
                     "static_pc_dynamic_counts": dict(pc_counts)},
        "pim_unique_page_fanout": {str(n): count for n, count in sorted(fanout.items())},
        "register_dependency_edges": edges,
        "operand_address_deltas": {name: _delta_histogram(values) for name, values in bases.items()},
        "pc_operand_segment_deltas": {f"{hex(pc)}:{name}": _delta_histogram(values) for (pc, name), values in sorted(streams.items())},
        "memory_footprint": stats, "assembly_trace_correlation": samples,
        "page_policy": runtime.page_policy.value, "address_mode": runtime.address_mode.value,
        "asid": runtime.asid,
    }


def write_analysis(runtime: PIMRuntime, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(analyze_runtime(runtime), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def write_access_csv(runtime: PIMRuntime, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["event_seq", "pim_seq", "event", "operation", "pc", "group", "slot", "mb", "kb",
              "operand", "access", "va", "length", "segment_index", "page_size", "vpn", "page_va", "page_offset", "bytes"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for ins in instruction_records(runtime):
            for fp in ins["footprints"]:
                for page in fp["pages"]:
                    row = {key: ins.get(key, "") for key in fields[:9]}
                    row.update(pc=hex(ins["pc"]), pim_seq=ins.get("seq", ""))
                    row.update({key: fp.get(key, "") for key in ("operand", "access", "length", "segment_index")})
                    row.update(va=hex(fp["va"]), page_size=page["page_size"], vpn=page["vpn"],
                               page_va=hex(page["va_base"]), page_offset=page["page_offset"], bytes=page["bytes"])
                    writer.writerow(row)
    return path


def write_pc_map_csv(runtime: PIMRuntime, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["event_seq", "pim_seq", "event", "operation", "pc", "source_registers", "destination_registers",
              "raw_predecessors", "group", "slot", "mb", "kb", "nominal_matrix_tile", "active_matrix_values",
              "vector_32bf16_block", "logical_output", "matrix_va", "vector_va", "result_va", "asm"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for ins in instruction_records(runtime):
            row = {key: ins.get(key, "") for key in fields}
            k0 = ins["kb"] * 32
            row.update(pc=hex(ins["pc"]), pim_seq=ins.get("seq", ""),
                       source_registers=";".join(ins["source_registers"]),
                       destination_registers=";".join(ins["destination_registers"]),
                       raw_predecessors=json.dumps(ins["register_dependencies"]),
                       logical_output=f"y[{k0}:{k0 + ins['valid_outputs']}]")
            for key in ("matrix_va", "vector_va", "result_va"):
                row[key] = hex(ins[key]) if ins.get(key) is not None else ""
            if ins["event"] == "PIM_OP":
                m0 = ins["mb"] * 32
                row.update(nominal_matrix_tile=f"A_tile[{m0}:{m0+32},{k0}:{k0+32}]",
                           active_matrix_values=f"A[{m0}:{m0+ins['valid_m']},{k0}:{k0+ins['valid_outputs']}]",
                           vector_32bf16_block=f"x_pad[{m0}:{m0+32}]")
            writer.writerow(row)
    return path
