"""Check four distinct PIM PCs through the real O3/MMU/backend entry point."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runner", type=Path)
    parser.add_argument("profile", type=Path)
    parser.add_argument("mmu", type=Path)
    args = parser.parse_args()
    profile = json.loads(args.profile.read_bytes())
    # Isolate compute capacity while retaining real L1 service and CPU ITLB walks.
    profile["pim"]["pim_perfect_l1"] = True
    profile["simulation"] = {"summary_only": False, "max_cycles": 100000}
    profile["physical_layout"] = {"policy": "champsim"}
    matrix, vector, code = 0x100000, 0x102000, 0x200000
    rows = [{"event": "TRACE_HEADER", "schema": "pim-mixed-trace-v12", "decode_windows": [],
             "measurement_begin_event_seq": 0},
            {"event": "VM_PAGES", "asid": 1, "segments": [
                {"va_base": matrix, "length": 4096, "page_size": 4096},
                {"va_base": vector, "length": 4096, "page_size": 4096}]}]
    for slot in range(4):
        registers = [64 + 2 * slot, 65 + 2 * slot]
        rows.append({"event": "CPU_OP", "operation": "VXORPS", "pc": code + slot * 8,
                     "event_seq": slot, "asid": 1, "source_registers": [],
                     "destination_registers": registers, "address_source_registers": []})
    for slot in range(4):
        registers = [64 + 2 * slot, 65 + 2 * slot]
        rows.append({"event": "PIM_OP", "operation": "PIM_VMM_ACC", "pc": code + 64 + slot * 8,
                     "event_seq": 4 + slot, "asid": 1, "source_registers": registers,
                     "destination_registers": registers, "address_source_registers": [],
                     "matrix_va": matrix + slot * 64, "vector_va": vector,
                     "matrix_layout": "column-major", "matrix_column_stride_bytes": 64,
                     "valid_m": 32, "valid_outputs": 32})
    with TemporaryDirectory(prefix="four-compute-") as scratch:
        directory = Path(scratch)
        pipeline, trace, output = (directory / name for name in ("pipeline.json", "trace.jsonl", "output.json"))
        pipeline.write_text(json.dumps(profile))
        trace.write_text("".join(json.dumps(row) + "\n" for row in rows))
        result = subprocess.run([str(args.runner.resolve()), str(pipeline), str(args.mmu.resolve()),
                                 str(trace), str(output)], capture_output=True, text=True, timeout=120)
        if result.returncode:
            raise RuntimeError(result.stderr[-2000:])
        report = json.loads(output.read_bytes())
        summary = report["summary"]
        backend = summary["bounded_backend"]
        assert summary["retired"] == 8
        assert backend["whole_run_peaks"]["computing"] == 4
        assert backend["measurement_counters"]["cycles_by_computing"]["4"] > 0
        assert backend["measurement_counters"]["completed"] == 4
        assert summary["instruction_translation"]["requests"] > 0
        assert summary["mmu_resources"]["l1_mshrs"] == 8
        assert summary["mmu_resources"]["stlb_mshrs"] == 16
        print(json.dumps({"status": "passed", "scope": "eight-instruction O3 functional gate",
                          "distinct_pim_pcs": 4, "computing_peak": 4,
                          "cycles_with_four_computes": backend["measurement_counters"]["cycles_by_computing"]["4"],
                          "retired": summary["retired"], "mmu": summary["mmu_resources"]}))


if __name__ == "__main__":
    main()
