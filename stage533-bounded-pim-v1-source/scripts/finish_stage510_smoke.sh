#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
trace_dir=$(realpath "${1:?completed trace directory}")
binary=$(realpath "${2:?verified native pim_ooo binary}")
output=$(realpath -m "${3:?new output directory}")
cpu_trace="$trace_dir/cpu.trace"
if [[ -f "$trace_dir/cpu.trace.gz" ]]; then
  [[ ! -e "$cpu_trace" ]] || { echo "ambiguous plain and compressed CPU traces" >&2; exit 2; }
  cpu_trace="$trace_dir/cpu.trace.gz"
fi
[[ -f "$cpu_trace" ]] || { echo "missing completed CPU trace" >&2; exit 2; }
[[ ! -e "$output" ]] || { echo "refusing existing output directory" >&2; exit 2; }
mkdir -p "$output"
cd "$root"
export PYTHONPATH="$root${PYTHONPATH:+:$PYTHONPATH}"
date -u +%FT%TZ
sha256sum "$binary" "$root/pimstack/mixed_trace_v10.py" "$root/pimstack/stage510_validation.py" \
  "$root/configs/stage510_decode_baseline.json" "$root/configs/stage510_decode_mmu.cfg" \
  "$trace_dir/markers.jsonl" > "$output/replay-inputs.sha256"
echo TRACE_HASH_START
sha256sum "$cpu_trace" >> "$output/replay-inputs.sha256"
echo NORMALIZE_START
python3 -m pimstack.mixed_trace_v10 --cpu-trace "$cpu_trace" \
  --markers "$trace_dir/markers.jsonl" --output "$output/mixed.jsonl.gz" > "$output/scan.json"
date -u +%FT%TZ
echo NORMALIZE_PASS_REPLAY_START
"$binary" "$root/configs/stage510_decode_baseline.json" "$root/configs/stage510_decode_mmu.cfg" \
  "$output/mixed.jsonl.gz" "$output/replay.json" > "$output/replay.stdout"
date -u +%FT%TZ
echo REPLAY_PASS_VALIDATION_START
python3 -m pimstack.stage510_validation --replay "$output/replay.json" --scan "$output/scan.json" \
  --workload "$trace_dir/workload.json" --output "$output/validation.json"
echo ACCOUNTING_VALIDATION_PASS
sha256sum "$output/mixed.jsonl.gz" "$output/replay.json" > "$output/results.sha256"
date -u +%FT%TZ
