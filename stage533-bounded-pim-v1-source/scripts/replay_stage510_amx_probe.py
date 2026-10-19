"""Reproduce real Pin -> normalized byte ranges -> native AMX timing plumbing.

The opcode timings are deliberate test constants, NOT a Xeon calibration.
"""
import argparse
import json
from pathlib import Path
import subprocess

from pimstack.amx_probe_trace import write_probe

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--binary", required=True)
p.add_argument("--probe-dir", required=True)
p.add_argument("--output", required=True)
a = p.parse_args()
root = Path(__file__).resolve().parents[1]
probe, output = Path(a.probe_dir), Path(a.output)
output.mkdir(parents=True, exist_ok=False)
scan = write_probe(probe / "cpu.jsonl", probe / "markers.jsonl", output / "mixed.jsonl")
profile = json.loads((root / "configs/stage510_decode_baseline.json").read_text())
profile["simulation"]["summary_only"] = False
profile["amx_timing"] = {
    "TDPBF16PS": {"latency": 17, "initiation_interval": 4, "unit": "test_compute"},
    **{op: {"latency": 3, "initiation_interval": 2, "unit": "test_control"}
       for op in ("TILEZERO", "TILERELEASE", "LDTILECFG", "STTILECFG")},
    **{op: {"latency": 7, "initiation_interval": 3, "unit": "test_load"}
       for op in ("TILELOADD", "TILELOADDT1")},
    "TILESTORED": {"latency": 5, "initiation_interval": 3, "unit": "test_store"}}
profile["assumptions"]["amx_timing"] = "Arbitrary non-unit correctness-test constants; not hardware timing."
(output / "profile.json").write_text(json.dumps(profile, indent=2) + "\n")
with (output / "replay.stdout").open("w") as log:
    subprocess.run([a.binary, str(output / "profile.json"), str(root / "configs/stage510_decode_mmu.cfg"),
                    str(output / "mixed.jsonl"), str(output / "replay.json")], stdout=log, check=True)
audit = json.loads((output / "replay.json").read_text())
s, records = audit["summary"], audit["instructions"]
assert s["status"] == "passed" and s["retired"] == scan["instructions"]
assert s["translation_requests"] == s["translation_responses"]
assert s["data_requests"] == s["data_responses"]
assert sum(x["bytes"] for r in records for x in r["data_accesses"]) == scan["memory_bytes"]
for r in records:
    op = r["cpu_opcode"]
    if op in profile["amx_timing"]:
        assert r["completed"] - r["issued"] == profile["amx_timing"][op]["latency"]
    if op in ("TILELOADD", "TILELOADDT1", "TILESTORED"):
        assert len(r["addresses"]) == 2 * r["amx"]["rows"]
        assert len(r["data_accesses"]) == 2 * r["amx"]["rows"]
        assert r["issued"] >= max(x["completed"] for x in r["data_accesses"])
result = {"status": "passed", "scan": scan, "cycles": s["cycles"],
          "amx_opcode_issues": s["amx_opcode_issues"], "translation_requests": s["translation_requests"],
          "data_requests": s["data_requests"], "timing": profile["assumptions"]["amx_timing"]}
(output / "validation.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
