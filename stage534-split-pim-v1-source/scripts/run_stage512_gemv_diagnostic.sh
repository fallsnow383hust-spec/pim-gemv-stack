#!/usr/bin/env bash
# A bounded repeat of an existing 1+1 native numerical smoke, with local diagnostics.
# No timing trace, no simulator replay, and no change to the model-logit gate.
set -euo pipefail
ulimit -c 0
if [[ $# -ne 8 ]]; then
  echo "usage: bash $0 <pin-root> <v12-pintool.so> <diagnostic-stage512-decode> <BF16.gguf> <prompt.txt> <prior-smoke-dir> <new-output-dir> <cpu-id>" >&2
  exit 2
fi
stack_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
pin_root=$(realpath "$1")
pintool=$(realpath "$2")
driver=$(realpath "$3")
model=$(realpath "$4")
prompt=$(realpath "$5")
prior=$(realpath "$6")
output=$(realpath -m "$7")
cpu=$8
limit=${STAGE512_DIAGNOSTIC_TIMEOUT_SECONDS:-1800}
[[ ! -e "$output" && $cpu =~ ^[0-9]+$ && $limit =~ ^[1-9][0-9]*$ ]] || {
  echo "require a new output directory, CPU ID and positive timeout" >&2; exit 2;
}
mkdir -p "$output"
checker="$stack_root/scripts/check_stage512_gemv_diagnostic.py"
phase=prepare
record_failure() {
  local status=$?
  if [[ $status -ne 0 ]]; then
    python3 "$checker" failed "$output" --phase "$phase" --exit-code "$status" || true
  fi
}
trap record_failure EXIT
python3 "$checker" prepare "$output" --prior-smoke "$prior" --driver "$driver" \
  --pintool "$pintool" --model "$model" --prompt "$prompt" --timeout "$limit"
mkdir "$output/native-pim"

phase=same-input-per-gemv-diagnostic
timeout --signal=TERM --kill-after=30s "${limit}s" taskset -c "$cpu" \
  env -u PIM_TRACE_DECODE_INDEX PIM_TRACE_DRIVER_ROI=1 PIM_STAGE512_NATIVE_GEMV=1 \
  PIM_STAGE512_VERIFY_GEMV=1 PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT="$output/gemv-diagnostic.jsonl" \
  "$pin_root/pin" -t "$pintool" -functional_only 1 \
  -o "$output/native-pim/functional-only.trace.jsonl" \
  -marker_output "$output/native-pim/functional-only.markers.jsonl" -- \
  "$driver" --model "$model" --prompt-file "$prompt" --warmup 1 --measured 1 \
  --teacher-forcing-file "$output/teacher.ids" \
  --output "$output/native-pim/workload.json" --routing-output "$output/native-pim/routing.json" \
  --logits-output "$output/native-pim/logits.f32" \
  > "$output/native-pim/stdout.log" 2> "$output/native-pim/stderr.log"

phase=diagnostic-summary
python3 "$checker" summarize "$output"
phase=completed
echo "Per-GEMV diagnostic completed. It does not replace the original model-logit acceptance result."
