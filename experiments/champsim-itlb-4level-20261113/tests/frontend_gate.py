"""Exercise the shared-ITLB runner with a six-instruction trace.

Usage: python frontend_gate.py RUNNER PIPELINE_JSON DATA_CFG ITLB_CFG
"""

import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def compare(runner, profile, disabled_cfg, enabled_cfg, directory, levels=4):
    code_a = 0x200000
    code_b = 0x400000
    header = {
        "event": "TRACE_HEADER", "schema": "pim-mixed-trace-v12",
        "decode_windows": [], "measurement_begin_event_seq": 2,
    }
    inventory = {
        "event": "VM_PAGES", "asid": 1,
        "segments": [{"va_base": code_a, "length": 4096, "page_size": 4096}],
    }
    pcs = [(1, code_a), (1, code_a + 64), (1, code_a + 128),
           (2, code_a + 128), (2, code_b), (2, code_b + 64)]
    trace = directory / "frontend.jsonl"
    rows = [header, inventory]
    for index, (asid, pc) in enumerate(pcs):
        accesses = [{"va": code_a + 17, "bytes": 4, "write": False}] if index == 2 else []
        rows.append({
            "event": "CPU_INSTR", "event_seq": index, "pc": pc, "asid": asid,
            "cpu_opcode": "MOV" if accesses else "NOP", "memory_accesses": accesses,
            "source_registers": [], "destination_registers": [], "address_source_registers": [],
        })
    trace.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def run(name, cfg, input_manifest=None):
        settings = json.loads(profile.read_text(encoding="utf-8"))
        settings["simulation"] = {"summary_only": False, "max_cycles": 100000}
        output_manifest = directory / (name + "_map.json")
        settings["physical_layout"] = {"policy": "champsim"}
        if input_manifest is None:
            settings["physical_layout"]["manifest_out"] = str(output_manifest)
        else:
            settings["physical_layout"]["manifest_in"] = str(input_manifest)
        pipeline = directory / (name + "_cfg.json")
        output = directory / (name + ".json")
        pipeline.write_text(json.dumps(settings), encoding="utf-8")
        result = subprocess.run([str(runner), str(pipeline), str(cfg), str(trace), str(output)],
                                text=True, capture_output=True, timeout=120)
        if result.returncode:
            raise RuntimeError(f"{name} exited {result.returncode}: {result.stderr[-1600:]}")
        artifact = json.loads(output.read_text(encoding="utf-8"))
        assert artifact["summary"]["status"] == "passed"
        assert artifact["summary"]["retired"] == len(pcs)
        assert artifact["summary"]["measurement"]["retired"] == len(pcs) - 2
        return artifact, output_manifest

    legacy, old_file = run("legacy", disabled_cfg)
    enabled, new_file = run("enabled", enabled_cfg)
    from_snapshot, _ = run("historical_manifest", enabled_cfg, old_file)
    old_map = json.loads(old_file.read_text(encoding="utf-8"))
    new_map = json.loads(new_file.read_text(encoding="utf-8"))
    assert len(old_map["rows"]) == 1 and new_map["rows"][:1] == old_map["rows"]
    assert len(new_map["rows"]) == 3
    layout = enabled["summary"]["physical_layout"]
    assert layout["instruction_pages"] == 3 and layout["code_only_pages"] == 2
    recovered = from_snapshot["summary"]["physical_layout"]
    assert recovered["source"] == "verified_data_manifest_with_native_code_extension"
    assert recovered["layout_sha256"] == layout["layout_sha256"] == new_map["layout_sha256"]
    assert len({row[2] for row in new_map["rows"]}) == 3

    run_summary = enabled["summary"]
    fi = run_summary["instruction_translation"]
    roi = run_summary["measurement"]["instruction_translation"]
    assert fi["completed"] == fi["requests"] == fi["hits"] + fi["misses"]
    assert 0 < roi["requests"] == roi["completed"] < fi["requests"]
    assert fi["walks"] == 3 and roi["walks"] == 2 and roi["hits"] >= 1
    assert fi["final_itlb_mshrs"] == 0 and list(run_summary["mmu_final_occupancy"]) == [0] * 5
    assert run_summary["mmu_resources"]["page_table_levels"] == levels
    for run_result in [legacy, enabled]:
        data = run_result["instructions"][2]["data_accesses"]
        assert len(data) == 1 and data[0]["pa"] == old_map["rows"][0][2] + 17
    assert enabled["instructions"][2]["addresses"][0]["path"] == "stlb"
    assert legacy["instructions"][2]["addresses"][0]["path"] == "walk"
    timed = run_summary["memory_hierarchy"]
    assert timed["pte_issued"] == timed["pte_completed"] and timed["pte_issued"] > levels
    assert timed["data_issued"] == timed["data_completed"] == 1
    assert legacy["summary"]["memory_hierarchy"]["pte_issued"] == levels
    print("PASS O3 mixed-trace fetch, separate address spaces, data hit in shared STLB,"
          " code inventory/layout, physical PTE path, warmup boundaries and drain")
    print(json.dumps({"fetch": fi, "roi": roi, "code_pages": layout["code_only_pages"],
                      "data_pa": old_map["rows"][0][2] + 17, "pte_reads": timed["pte_issued"]},
                     sort_keys=True))


def pim_translation(runner, profile, cfg, directory):
    matrix, vector = 0x800000, 0xc00000
    rows = [
        {"event": "TRACE_HEADER", "schema": "pim-mixed-trace-v12",
         "decode_windows": [], "measurement_begin_event_seq": 1},
        {"event": "VM_PAGES", "asid": 1, "segments": [
            {"va_base": matrix, "length": 8192, "page_size": 4096},
            {"va_base": vector, "length": 4096, "page_size": 4096}]},
        {"event": "CPU_OP", "operation": "VXORPS", "pc": 0x200000,
         "event_seq": 0, "asid": 1, "source_registers": [],
         "destination_registers": [64, 65], "address_source_registers": []},
        {"event": "PIM_OP", "operation": "PIM_VMM_ACC", "pc": 0x400000,
         "event_seq": 1, "asid": 1, "source_registers": [64, 65],
         "destination_registers": [64, 65], "address_source_registers": [128, 129, 130],
         "matrix_va": matrix, "vector_va": vector, "matrix_layout": "column-major",
         "matrix_column_stride_bytes": 4096, "valid_m": 32, "valid_outputs": 2},
    ]
    trace, config, output = (directory / name for name in ("pim.jsonl", "pim_cfg.json", "pim_out.json"))
    trace.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    settings = json.loads(profile.read_text(encoding="utf-8"))
    settings["simulation"] = {"summary_only": False, "max_cycles": 100000}
    settings["physical_layout"] = {"policy": "champsim"}
    config.write_text(json.dumps(settings), encoding="utf-8")
    result = subprocess.run([str(runner), str(config), str(cfg), str(trace), str(output)],
                            text=True, capture_output=True, timeout=120)
    if result.returncode:
        raise RuntimeError(f"PIM trace exited {result.returncode}: {result.stderr[-1600:]}")
    data = json.loads(output.read_text(encoding="utf-8"))
    summary, pim = data["summary"], data["instructions"][1]
    roi = summary["measurement"]
    assert summary["status"] == "passed" and summary["retired"] == 2 and summary["pim_issued"] == 1
    assert roi["retired"] == 1 and pim["pc"] == 0x400000 and not pim["fault"]
    # Only the PIM instruction is admitted after the drained boundary. Its PC
    # is on a different code page than the register-producing CPU instruction.
    fetch = roi["instruction_translation"]
    assert fetch["requests"] == fetch["completed"] == fetch["misses"] == fetch["walks"] == 1
    assert fetch["hits"] == 0 and summary["physical_layout"]["code_only_pages"] == 2
    assert {a["va"] for a in pim["addresses"]} == {matrix, matrix + 4096, vector}
    assert all(a["returned"] and not a["fault"] and a["path"] == "walk" for a in pim["addresses"])
    owners = roi["translation_accounting"]["by_owner"]
    for kind, count in (("pim_matrix", 2), ("pim_vector", 1)):
        assert owners[kind]["requests"] == owners[kind]["completed"] == owners[kind]["completed_walks"] == count
        assert sum(owners[kind]["pte_references"][level] for level in ("l1d", "l2", "llc", "dram")) > 0
    matrix_pte_reads = sum(owners["pim_matrix"]["pte_transactions"][level]
                           for level in ("l1d", "l2", "llc", "dram"))
    mem = summary["memory_hierarchy"]
    assert matrix_pte_reads > 0 and mem["pte_issued"] == mem["pte_completed"] > 0
    assert pim["data_accesses"] == [] and mem["data_issued"] == mem["data_completed"] == 0
    print("PASS PIM instruction fetch and matrix/vector PTE reads with zero CPU payload reads")
    print(json.dumps({"pim_fetch_walks": fetch["walks"], "matrix_pages": 2, "vector_pages": 1,
                      "matrix_pte_transactions": matrix_pte_reads, "cpu_payload_reads": mem["data_issued"]},
                     sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("runner", "pipeline_json", "data_cfg", "itlb_cfg"):
        parser.add_argument(arg, type=Path)
    parser.add_argument('--page-table-levels', choices=(4, 5), type=int, default=4)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="champsim-itlb-gate-") as tmp:
        compare(args.runner.resolve(), args.pipeline_json, args.data_cfg, args.itlb_cfg, Path(tmp), args.page_table_levels)
        pim_translation(args.runner.resolve(), args.pipeline_json, args.itlb_cfg, Path(tmp))
