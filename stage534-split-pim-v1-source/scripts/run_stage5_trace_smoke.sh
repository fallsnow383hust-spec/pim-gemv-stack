#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "usage: $0 PIN_ROOT CHAMPSIM_ROOT" >&2
  exit 2
fi

pin_root=$(realpath "$1")
champsim_root=$(realpath "$2")
repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
python_bin=${PYTHON:-"$repo_root/.venv/bin/python"}
out="$repo_root/artifacts/stage5-1c1t-smoke"
report="$repo_root/reports/stage5-1c1t-smoke"
mkdir -p "$out"
mkdir -p "$report"

gcc -std=c11 -O2 -Wall -Wextra -Werror \
  "$repo_root/stage5/reference_workload.c" -o "$out/reference_workload"

make -C "$champsim_root/tracer/pin" PIN_ROOT="$pin_root" obj-intel64/pim_mix_tracer.so

allowed=$(taskset -pc $$ | grep -oE '[0-9,-]+$')
core=${allowed%%,*}
core=${core%%-*}

taskset -c "$core" "$pin_root/pin" \
  -t "$champsim_root/tracer/pin/obj-intel64/pim_mix_tracer.so" \
  -o "$out/cpu.trace" -marker_output "$out/markers.jsonl" \
  -t 1000000 -- "$out/reference_workload" | tee "$out/workload.log"

"$python_bin" -m pimstack mix-trace \
  --cpu-trace "$out/cpu.trace" \
  --markers "$out/markers.jsonl" \
  --output "$out/mixed.jsonl" | tee "$out/normalize.log"

"$python_bin" - "$out/markers.jsonl" "$out/mixed.jsonl" "$report/results.json" <<'PY' | tee "$report/smoke.log"
import json, sys
from pathlib import Path
markers = [json.loads(x) for x in Path(sys.argv[1]).read_text().splitlines()]
mixed = [json.loads(x) for x in Path(sys.argv[2]).read_text().splitlines()]
summary = next(x for x in markers if x["event"] == "TRACE_SUMMARY")
assert summary["single_thread_violations"] == 0
assert summary["core_migrations"] == 0
assert summary["suppressed_reference_instructions"] > 0
events = mixed[2:]
assert any(x["event"] == "CPU_INSTR" for x in events)
assert any(x["event"] == "PIM_OP" for x in events)
assert [x["event_seq"] for x in events] == list(range(len(events)))
result = {
    "status": "passed",
    "cpu_instructions": sum(x["event"] == "CPU_INSTR" for x in events),
    "pim_instructions": sum(x["event"] == "PIM_OP" for x in events),
    "pim_support_instructions": sum(x["event"] == "CPU_OP" for x in events),
    "suppressed_reference_instructions": summary["suppressed_reference_instructions"],
    "single_thread_violations": summary["single_thread_violations"],
    "core_migrations": summary["core_migrations"],
    "core_id": summary["core_id"],
}
Path(sys.argv[3]).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result, indent=2))
PY
