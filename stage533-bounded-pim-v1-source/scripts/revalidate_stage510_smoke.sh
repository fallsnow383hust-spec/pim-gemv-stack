#!/usr/bin/env bash
# Recheck completed artifacts without rerunning or changing their native replay.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
replay=$(realpath "${1:?completed replay directory}")
trace=$(realpath "${2:?completed trace directory}")
output=$(realpath -m "${3:?new audit output directory}")
[[ ! -e "$output" ]] || { echo "refusing existing output directory" >&2; exit 2; }
mkdir -p "$output"
cd "$root"
export PYTHONPATH="$root${PYTHONPATH:+:$PYTHONPATH}"
sha256sum "$replay/replay.json" "$replay/scan.json" "$trace/markers.jsonl" "$trace/workload.json" \
  "$root/pimstack/stage510_validation.py" "$root/scripts/revalidate_stage510_smoke.sh" > "$output/inputs.sha256"
python3 - "$trace/markers.jsonl" "$replay/scan.json" "$output/marker-boundary.json" <<'PY'
import json
import sys
from pimstack.mixed_trace_v10 import read_markers

_, markers, _ = read_markers(sys.argv[1])  # Also checks marker nesting and ownership.
with open(sys.argv[2]) as handle:
    scan = json.load(handle)
measure = next(r for r in markers if r["event"] == "MEASURE_BEGIN")
begin = next(r for r in markers if r["event"] == "DECODE_BEGIN" and r["decode_index"] == measure["decode_index"])
window = scan["decode_windows"][measure["decode_index"]]
raw_gap = begin["cpu_instruction_index"] - measure["cpu_instruction_index"]
mixed_gap = window["begin_event_seq"] - scan["measurement_begin_event_seq"]
if raw_gap != mixed_gap or raw_gap < 0 or window["phase"] != "measured":
    raise ValueError("sidecar and normalized measurement boundaries disagree")
with open(sys.argv[3], "x") as handle:
    json.dump({"status": "passed", "measure_marker": measure, "decode_marker": begin,
               "raw_cpu_gap": raw_gap, "normalized_event_gap": mixed_gap}, handle, indent=2)
    handle.write("\n")
PY
python3 -m pimstack.stage510_validation --replay "$replay/replay.json" --scan "$replay/scan.json" \
  --workload "$trace/workload.json" --output "$output/validation.json"
sha256sum --check "$output/inputs.sha256"
echo ACCOUNTING_REVALIDATION_PASS
