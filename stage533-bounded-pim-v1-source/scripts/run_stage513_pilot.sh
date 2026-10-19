#!/usr/bin/env bash
# Complete fixed-input CPU/PIM mixed capture; never silently crop or sample.
set -euo pipefail
ulimit -c 0
[[ $# == 7 ]] || { echo 'usage: run_stage513_pilot.sh <pin-root> <pintool> <clean-driver> <reference-driver> <model.gguf> <prompt> <new-output>'; exit 2; }
stack=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
pin=$(realpath "$1"); tool=$(realpath "$2"); driver=$(realpath "$3")
reference=$(realpath "$4"); model=$(realpath "$5"); prompt=$(realpath "$6")
out=$(realpath -m "$7")
[[ ! -e "$out" ]] || { echo 'refusing existing output'; exit 2; }
# Explicit pilot scope: 1 warmup + 1 measured token, not a steady-state result.
warmup=1; measured=1
cpu=$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')
free_kib=$(df --output=avail -k "$(dirname "$out")" | tail -1)
[[ $free_kib -gt $((80 * 1024 * 1024)) ]] || { echo 'need >80 GiB free for guarded pilot'; exit 2; }
# Each output is capped at 24 GiB; source+normalized trace <=48 GiB. A cap
# hit invalidates this run; it is not a shortened successful measurement.
ulimit -f $((24 * 1024 * 1024))
mkdir -p "$out/reference"
phase=reference
compressor=""
cleanup() {
  status=$?
  if [[ -n "$compressor" ]]; then kill "$compressor" 2>/dev/null || true; fi
  [[ ! -p "$out/native.fifo" ]] || rm -- "$out/native.fifo"
  printf '%s\t%s\n' "$phase" "$status" > "$out/exit-state.tsv"
}
trap cleanup EXIT
sha256sum "$tool" "$driver" "$reference" "$model" "$prompt" > "$out/inputs.sha256"
timeout --signal=TERM --kill-after=20s 1800s taskset -c "$cpu" \
  env -u PIM_STAGE512_VERIFY_GEMV -u PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT \
  PIM_STAGE512_NATIVE_GEMV=0 PIM_TRACE_DRIVER_ROI=1 \
  "$reference" --model "$model" --prompt-file "$prompt" --warmup "$warmup" --measured "$measured" --kv-cache-f32 \
  --output "$out/reference/workload.json" --routing-output "$out/reference/routing.json" \
  > "$out/reference/stdout.log" 2> "$out/reference/stderr.log"
python3 - "$out" <<'PY'
import json, pathlib, sys
p = pathlib.Path(sys.argv[1])
w = json.loads((p/'reference/workload.json').read_text())
r = json.loads((p/'reference/routing.json').read_text())
assert w['passed'] and w['completed_decode_tokens'] == 2
assert not r['overflow']
assert any(x['route'] == 'amx_bf16_gemm' for x in r['records'])
assert not any(x['route'] in ('amx_error', 'reference_bf16_gemm') or
               (x['route'] == 'cpu_fallback' and x['weight_type'] == 'bf16') for x in r['records'])
(p/'teacher.ids').write_text('\n'.join(map(str, w['decode_input_token_ids']))+'\n')
PY
phase=capture
printf '%s\n' "$phase" > "$out/phase.txt"
mkfifo "$out/native.fifo"
gzip -1 -n < "$out/native.fifo" > "$out/native.jsonl.gz" &
compressor=$!
/usr/bin/time -v -o "$out/capture-resource.txt" \
  timeout --signal=TERM --kill-after=30s 8h taskset -c "$cpu" \
  env -u PIM_TRACE_DECODE_INDEX -u PIM_STAGE512_VERIFY_GEMV -u PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT \
  PIM_STAGE512_NATIVE_GEMV=1 PIM_TRACE_DRIVER_ROI=1 \
  "$pin/pin" -t "$tool" -native_boundaries 1 -t 2000000000 \
  -o "$out/native.fifo" -marker_output "$out/markers.jsonl" -- \
  "$driver" --model "$model" --prompt-file "$prompt" --warmup "$warmup" --measured "$measured" --kv-cache-f32 \
  --teacher-forcing-file "$out/teacher.ids" --traced \
  --output "$out/workload.json" --routing-output "$out/routing.json" \
  > "$out/stdout.log" 2> "$out/stderr.log"
wait "$compressor"
compressor=""
gzip --test "$out/native.jsonl.gz"
python3 "$stack/scripts/check_stage513_capture.py" "$out"
phase=conversion
printf '%s\n' "$phase" > "$out/phase.txt"
cd "$stack"
/usr/bin/time -v -o "$out/conversion-resource.txt" \
  timeout --signal=TERM --kill-after=30s 8h python3 -m pimstack.native_pim_trace \
  --native-trace "$out/native.jsonl.gz" --markers "$out/markers.jsonl" \
  --output "$out/mixed-v12.jsonl.gz" > "$out/conversion.json" 2> "$out/conversion.err"
sha256sum "$out/native.jsonl.gz" "$out/mixed-v12.jsonl.gz" "$out/markers.jsonl" > "$out/trace.sha256"
phase=complete
printf '%s\n' "$phase" > "$out/phase.txt"
echo 'PILOT_COMPLETE: use actual resource/byte counts to budget a longer capture; not a formal steady-state result.'
