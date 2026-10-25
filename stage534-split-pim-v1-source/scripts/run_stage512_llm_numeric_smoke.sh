#!/usr/bin/env bash
# Exactly 1 warm-up + 1 measured decode token. No full CPU trace or replay.
set -euo pipefail
ulimit -c 0
if [[ $# -lt 6 || $# -gt 7 ]]; then
  echo "usage: bash $0 <pin-root> <v12-pintool.so> <stage512-decode> <BF16.gguf> <new-output-dir> <cpu-id> [short-prompt.txt]" >&2
  exit 2
fi
stack_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
pin_root=$(realpath "$1")
pintool=$(realpath "$2")
driver=$(realpath "$3")
model=$(realpath "$4")
output=$(realpath -m "$5")
cpu=$6
prompt=$(realpath "${7:-$stack_root/integrations/llama_cpp/stage512/numeric_smoke_prompt.txt}")
limit=${STAGE512_NUMERIC_TIMEOUT_SECONDS:-1800}
[[ ! -e "$output" && $cpu =~ ^[0-9]+$ && $limit =~ ^[1-9][0-9]*$ ]] || {
  echo "require a new output directory, CPU ID and positive timeout" >&2; exit 2;
}
mkdir -p "$output"
checker="$stack_root/scripts/check_stage512_llm_numeric.py"
phase=prepare
record_failure() {
  local status=$?
  if [[ $status -ne 0 ]]; then
    python3 "$checker" failed "$output" --phase "$phase" --exit-code "$status" || true
  fi
}
trap record_failure EXIT
python3 "$checker" prepare "$output" --driver "$driver" --pintool "$pintool" \
  --model "$model" --prompt "$prompt" --timeout "$limit"
mkdir "$output/cpu-reference" "$output/native-pim"

phase=cpu-reference
timeout --signal=TERM --kill-after=30s "${limit}s" taskset -c "$cpu" \
  env -u PIM_TRACE_DECODE_INDEX -u PIM_STAGE512_VERIFY_GEMV -u PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT \
  PIM_TRACE_DRIVER_ROI=1 PIM_STAGE512_NATIVE_GEMV=0 \
  "$driver" --model "$model" --prompt-file "$prompt" --warmup 1 --measured 1 \
  --output "$output/cpu-reference/workload.json" --routing-output "$output/cpu-reference/routing.json" \
  --logits-output "$output/cpu-reference/logits.f32" \
  > "$output/cpu-reference/stdout.log" 2> "$output/cpu-reference/stderr.log"

phase=teacher-inputs
python3 "$checker" teacher "$output"

phase=native-pim
timeout --signal=TERM --kill-after=30s "${limit}s" taskset -c "$cpu" \
  env -u PIM_TRACE_DECODE_INDEX -u PIM_STAGE512_VERIFY_GEMV -u PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT \
  PIM_TRACE_DRIVER_ROI=1 PIM_STAGE512_NATIVE_GEMV=1 \
  "$pin_root/pin" -t "$pintool" -functional_only 1 \
  -o "$output/native-pim/functional-only.trace.jsonl" \
  -marker_output "$output/native-pim/functional-only.markers.jsonl" -- \
  "$driver" --model "$model" --prompt-file "$prompt" --warmup 1 --measured 1 \
  --teacher-forcing-file "$output/teacher.ids" \
  --output "$output/native-pim/workload.json" --routing-output "$output/native-pim/routing.json" \
  --logits-output "$output/native-pim/logits.f32" \
  > "$output/native-pim/stdout.log" 2> "$output/native-pim/stderr.log"

phase=numeric-comparison
python3 "$checker" compare "$output"
phase=completed
echo "Short same-input numeric smoke finished. This is not a full LLM trace, simulator replay, or model-quality certification."
