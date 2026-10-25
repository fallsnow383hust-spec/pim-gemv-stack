#!/usr/bin/env bash
set -euo pipefail
if [[ $# -lt 7 || $# -gt 10 ]]; then
  echo "usage: $0 <pin-root> <v10-pintool.so> <stage510-decode> <model.gguf> <prompt.txt> <new-output-dir> <cpu-id> [warmup=8] [measured=32] [teacher-token-ids-file]" >&2
  exit 2
fi
pin_root=$(realpath "$1")
pintool=$(realpath "$2")
driver=$(realpath "$3")
model=$(realpath "$4")
prompt=$(realpath "$5")
output_dir=$(realpath -m "$6")
cpu_id=$7
warmup=${8:-8}
measured=${9:-32}
[[ ! -e "$output_dir" ]] || { echo "refusing existing output directory" >&2; exit 2; }
[[ $warmup =~ ^[1-9][0-9]*$ && $measured =~ ^[1-9][0-9]*$ && $cpu_id =~ ^[0-9]+$ ]] || exit 2
teacher_args=()
if [[ $# -eq 10 ]]; then teacher_args=(--teacher-forcing-file "$(realpath "${10}")"); fi
mkdir -p "$output_dir"
cpu_trace="$output_dir/cpu.trace"
gzip_pid=""
trace_fifo="$output_dir/cpu-stream.fifo"
cleanup() {
  if [[ -n "$gzip_pid" ]]; then kill "$gzip_pid" 2>/dev/null || true; fi
  if [[ -p "$trace_fifo" ]]; then rm -- "$trace_fifo"; fi
}
trap cleanup EXIT
if [[ ${STAGE510_COMPRESS_TRACE:-0} == 1 ]]; then
  # Compression is lossless; no instruction is dropped to fit the disk budget.
  mkfifo "$trace_fifo"
  gzip -1 -n < "$trace_fifo" > "$output_dir/cpu.trace.gz" &
  gzip_pid=$!
  cpu_trace="$trace_fifo"
fi
sha256sum "$model" "$prompt" "$driver" "$pintool" > "$output_dir/input.sha256"
if [[ $# -eq 10 ]]; then sha256sum "${teacher_args[1]}" >> "$output_dir/input.sha256"; fi
# Unlike Stage 5, the cap is a guardrail, not an implicit early-stop policy.
# The collector and validation below must reject a cap-truncated ROI.
taskset -c "$cpu_id" env -u PIM_TRACE_DECODE_INDEX PIM_TRACE_DRIVER_ROI=1 \
  "$pin_root/pin" -t "$pintool" \
  -o "$cpu_trace" -marker_output "$output_dir/markers.jsonl" \
  -t "${STAGE510_TRACE_MAX_INSTRUCTIONS:-2000000000}" -- \
  "$driver" --model "$model" --prompt-file "$prompt" --warmup "$warmup" --measured "$measured" \
  --traced --output "$output_dir/workload.json" --routing-output "$output_dir/routing.json" \
  "${teacher_args[@]}" > "$output_dir/workload.out" 2> "$output_dir/workload.err"
if [[ -n "$gzip_pid" ]]; then
  wait "$gzip_pid"
  gzip_pid=""
  gzip --test "$output_dir/cpu.trace.gz"
fi
python3 - "$output_dir" "$warmup" "$measured" <<'PY'
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
warmup, measured = map(int, sys.argv[2:])
workload = json.loads((root / "workload.json").read_text())
assert workload["passed"] and workload["traced"] and not workload["reference_gemm"]
assert workload["completed_decode_tokens"] == warmup + measured
routing = json.loads((root / "routing.json").read_text())
assert not routing["overflow"] and not routing["native_timing_enabled"]
assert not any(r["route"] in ("amx_error", "reference_bf16_gemm") for r in routing["records"])
assert not any(r["route"] == "cpu_fallback" and r["weight_type"] == "bf16" for r in routing["records"])
records = [json.loads(line) for line in (root / "markers.jsonl").read_text().splitlines()]
summary = records[-1]
assert summary["event"] == "TRACE_SUMMARY" and summary["roi_closed"]
for field in ("single_thread_violations", "core_migrations"):
    assert summary.get(field) == 0, (field, summary.get(field))
for field in ("trace_truncated", "truncated", "instruction_limit_reached"):
    assert not summary.get(field, False), (field, summary.get(field))
for event in ("DECODE_BEGIN", "DECODE_END"):
    windows = [r for r in records if r.get("event") == event]
    assert [r["decode_index"] for r in windows] == list(range(warmup + measured)), event
starts = [r for r in records if r.get("event") == "MEASURE_BEGIN"]
assert len(starts) == 1 and starts[0]["decode_index"] == warmup
print(json.dumps({"status": "passed", "warmup": warmup, "measured": measured,
                  "note": "native prefill is outside ROI; replay must consume warmup before measuring"}, indent=2))
PY
