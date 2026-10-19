#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
pin=$(realpath "${1:?Pin root}")
output=$(realpath -m "${2:?new probe output directory}")
[[ ! -e "$output" ]] || { echo "refusing existing output directory" >&2; exit 2; }
mkdir -p "$output"
mkfifo "$output/cpu.fifo"
gzip_pid=""
cleanup() {
  if [[ -n "$gzip_pid" ]]; then kill "$gzip_pid" 2>/dev/null || true; fi
  if [[ -p "$output/cpu.fifo" ]]; then rm -- "$output/cpu.fifo"; fi
}
trap cleanup EXIT
gzip -1 -n < "$output/cpu.fifo" > "$output/cpu.trace.gz" &
gzip_pid=$!
taskset -c 0 "$pin/pin" -t "$root/integrations/champsim/obj-intel64/pim_mix_tracer_v10.so" \
  -o "$output/cpu.fifo" -marker_output "$output/markers.jsonl" -- \
  "$root/integrations/champsim/amx_trace_probe" > "$output/addresses.json" 2> "$output/probe.err"
wait "$gzip_pid"
gzip_pid=""
gzip --test "$output/cpu.trace.gz"
gzip -cd "$output/cpu.trace.gz" > "$output/cpu.jsonl"
python3 "$root/integrations/champsim/validate_amx_probe.py" "$output/cpu.jsonl" \
  "$output/markers.jsonl" "$output/addresses.json" > "$output/validation.json"
sha256sum "$output/cpu.trace.gz" "$output/cpu.jsonl" > "$output/results.sha256"
cat "$output/validation.json"
