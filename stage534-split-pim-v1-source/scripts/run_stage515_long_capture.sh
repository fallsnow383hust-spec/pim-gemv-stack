#!/usr/bin/env bash
# Capture a complete fixed-input multi-token CPU/PIM trace. The output path
# must be new; file caps and timeouts are failure guards, never truncation rules.
set -euo pipefail
ulimit -c 0

if [[ $# -ne 11 ]]; then
  echo "usage: $0 <stack-root> <pin-root> <pintool> <clean-driver> <reference-driver> <model.gguf> <prompt> <new-output> <cpu> <warmup> <measured>" >&2
  exit 2
fi

stack=$(realpath "$1")
pin=$(realpath "$2")
tool=$(realpath "$3")
driver=$(realpath "$4")
reference=$(realpath "$5")
model=$(realpath "$6")
prompt=$(realpath "$7")
out=$(realpath -m "$8")
cpu=$9
warmup=${10}
measured=${11}

[[ $cpu =~ ^[0-9]+$ && $warmup =~ ^[1-9][0-9]*$ && $measured =~ ^[1-9][0-9]*$ ]] || {
  echo "cpu, warmup and measured must be non-negative/positive integers" >&2
  exit 2
}
[[ ! -e "$out" ]] || { echo "refusing existing output: $out" >&2; exit 2; }

expected=$((warmup + measured))
min_free_gib=${STAGE515_MIN_FREE_GIB:-180}
file_cap_gib=${STAGE515_FILE_CAP_GIB:-96}
capture_timeout=${STAGE515_CAPTURE_TIMEOUT:-12h}
conversion_timeout=${STAGE515_CONVERSION_TIMEOUT:-24h}
trace_max=${STAGE515_TRACE_MAX_INSTRUCTIONS:-2000000000}
free_kib=$(df --output=avail -k "$(dirname "$out")" | tail -1)
[[ $free_kib -gt $((min_free_gib * 1024 * 1024)) ]] || {
  echo "need >${min_free_gib} GiB free for guarded long capture" >&2
  exit 2
}

# ulimit -f is expressed in KiB on this host. A cap hit invalidates the run.
ulimit -f $((file_cap_gib * 1024 * 1024))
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
python3 - "$out" "$cpu" "$warmup" "$measured" "$min_free_gib" "$file_cap_gib" \
  "$capture_timeout" "$conversion_timeout" "$trace_max" <<'PY'
import json, pathlib, sys, time
out = pathlib.Path(sys.argv[1])
keys = ('cpu', 'warmup', 'measured', 'minimum_free_gib', 'per_file_cap_gib',
        'capture_timeout', 'conversion_timeout', 'trace_max_instructions')
values = [int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]),
          int(sys.argv[6]), sys.argv[7], sys.argv[8], int(sys.argv[9])]
(out / 'capture-plan.json').write_text(json.dumps(dict(zip(keys, values),
    schema='stage515-long-capture-plan-v1', started_at=time.strftime('%Y-%m-%dT%H:%M:%S%z'),
    fixed_teacher_inputs=True, kv_cache='f32', prefill_in_trace=False), indent=2) + '\n')
PY

/usr/bin/time -v -o "$out/reference/resources.txt" \
  timeout --signal=TERM --kill-after=30s 1h taskset -c "$cpu" \
  env -u PIM_STAGE512_VERIFY_GEMV -u PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT \
  PIM_STAGE512_NATIVE_GEMV=0 PIM_TRACE_DRIVER_ROI=1 \
  "$reference" --model "$model" --prompt-file "$prompt" --warmup "$warmup" --measured "$measured" --kv-cache-f32 \
  --output "$out/reference/workload.json" --routing-output "$out/reference/routing.json" \
  > "$out/reference/stdout.log" 2> "$out/reference/stderr.log"

python3 - "$out" "$expected" <<'PY'
import json, pathlib, sys
p = pathlib.Path(sys.argv[1]); expected = int(sys.argv[2])
w = json.loads((p / 'reference/workload.json').read_text())
r = json.loads((p / 'reference/routing.json').read_text())
assert w['passed'] and not w.get('eos_early', False)
assert w['completed_decode_tokens'] == expected
assert len(w['decode_input_token_ids']) == expected
assert w['kv_cache_type'] == 'f32'
assert not r['overflow']
assert any(x['route'] == 'amx_bf16_gemm' for x in r['records'])
assert not any(x['route'] in ('amx_error', 'reference_bf16_gemm') or
               (x['route'] == 'cpu_fallback' and x['weight_type'] == 'bf16') for x in r['records'])
(p / 'teacher.ids').write_text('\n'.join(map(str, w['decode_input_token_ids'])) + '\n')
PY

phase=capture
printf '%s\n' "$phase" > "$out/phase.txt"
mkfifo "$out/native.fifo"
gzip -1 -n < "$out/native.fifo" > "$out/native.jsonl.gz" &
compressor=$!
/usr/bin/time -v -o "$out/capture-resource.txt" \
  timeout --signal=TERM --kill-after=30s "$capture_timeout" taskset -c "$cpu" \
  env -u PIM_TRACE_DECODE_INDEX -u PIM_STAGE512_VERIFY_GEMV -u PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT \
  PIM_STAGE512_NATIVE_GEMV=1 PIM_TRACE_DRIVER_ROI=1 \
  "$pin/pin" -t "$tool" -native_boundaries 1 -t "$trace_max" \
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
  timeout --signal=TERM --kill-after=30s "$conversion_timeout" python3 -m pimstack.native_pim_trace \
  --native-trace "$out/native.jsonl.gz" --markers "$out/markers.jsonl" \
  --output "$out/mixed-v12.jsonl.gz" > "$out/conversion.json" 2> "$out/conversion.err"
gzip --test "$out/mixed-v12.jsonl.gz"
sha256sum "$out/native.jsonl.gz" "$out/mixed-v12.jsonl.gz" "$out/markers.jsonl" > "$out/trace.sha256"

phase=complete
printf '%s\n' "$phase" > "$out/phase.txt"
echo "STAGE515_LONG_CAPTURE_COMPLETE warmup=$warmup measured=$measured output=$out"
