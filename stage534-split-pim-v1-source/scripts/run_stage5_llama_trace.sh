#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 6 || $# -gt 7 ]]; then
  echo "usage: $0 <pin-root> <pintool.so> <llama-simple> <model.gguf> <output-dir> <cpu-id> [decode-index]" >&2
  exit 2
fi

pin_root=$(realpath "$1")
pintool=$(realpath "$2")
llama_simple=$(realpath "$3")
model=$(realpath "$4")
output_dir=$5
cpu_id=$6
decode_index=${7:-0}

for path in "$pin_root/pin" "$pintool" "$llama_simple" "$model"; do
  if [[ ! -e "$path" ]]; then
    echo "missing required path: $path" >&2
    exit 2
  fi
done
if [[ -e "$output_dir/cpu.trace" || -e "$output_dir/markers.jsonl" ]]; then
  echo "refusing to overwrite an existing Stage 5 trace in $output_dir" >&2
  exit 2
fi

mkdir -p "$output_dir"
taskset -c "$cpu_id" env PIM_TRACE_DECODE_INDEX="$decode_index" \
  "$pin_root/pin" -t "$pintool" \
  -o "$output_dir/cpu.trace" \
  -marker_output "$output_dir/markers.jsonl" \
  -t 20000000 -- \
  "$llama_simple" -m "$model" -n 2 "The capital of France is" \
  >"$output_dir/workload.out" 2>"$output_dir/workload.err"

python3 - "$output_dir/markers.jsonl" <<'PY'
import json
import pathlib
import sys

records = [json.loads(line) for line in pathlib.Path(sys.argv[1]).read_text().splitlines()]
summary = records[-1]
if summary.get("event") != "TRACE_SUMMARY":
    raise SystemExit("missing TRACE_SUMMARY")
for field in ("single_thread_violations", "core_migrations"):
    if summary.get(field) != 0:
        raise SystemExit(f"Stage 5 1C1T rejection: {field}={summary.get(field)}")
if not summary.get("roi_closed"):
    raise SystemExit("Stage 5 1C1T rejection: ROI was not closed")
print(json.dumps(summary, indent=2))
PY
