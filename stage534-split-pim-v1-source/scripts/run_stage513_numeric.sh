#!/usr/bin/env bash
set -euo pipefail
ulimit -c 0
[[ $# == 9 ]] || { echo 'usage: run_stage513_numeric.sh <pin-root> <tool> <numeric-driver> <reference-driver> <model> <prompt> <pilot> <new-output> <cpu>'; exit 2; }
stack=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
pin=$(realpath "$1"); tool=$(realpath "$2"); driver=$(realpath "$3"); reference=$(realpath "$4")
model=$(realpath "$5"); prompt=$(realpath "$6"); pilot=$(realpath "$7"); out=$(realpath -m "$8"); cpu=$9
[[ ! -e "$out" && $cpu =~ ^[0-9]+$ ]] || exit 2
mkdir -p "$out/cpu-reference" "$out/native-pim"
phase=reference
trap 'printf "%s\t%s\n" "$phase" "$?" > "$out/exit-state.tsv"' EXIT
sha256sum "$driver" "$reference" "$tool" "$model" "$prompt" "$pilot/teacher.ids" \
  "$stack/scripts/check_stage513_numeric.py" > "$out/inputs.sha256"
common=(--model "$model" --prompt-file "$prompt" --warmup 1 --measured 1 --kv-cache-f32
        --teacher-forcing-file "$pilot/teacher.ids")
/usr/bin/time -v -o "$out/cpu-reference/resources.txt" timeout --signal=TERM --kill-after=30s 1800s \
  taskset -c "$cpu" env -u PIM_STAGE512_VERIFY_GEMV -u PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT \
  PIM_STAGE512_NATIVE_GEMV=0 PIM_TRACE_DRIVER_ROI=1 \
  "$reference" "${common[@]}" --output "$out/cpu-reference/workload.json" \
  --routing-output "$out/cpu-reference/routing.json" --logits-output "$out/cpu-reference/logits.f32" \
  > "$out/cpu-reference/stdout.log" 2> "$out/cpu-reference/stderr.log"
phase=native-functional
/usr/bin/time -v -o "$out/native-pim/resources.txt" timeout --signal=TERM --kill-after=30s 1800s \
  taskset -c "$cpu" env -u PIM_STAGE512_VERIFY_GEMV -u PIM_STAGE512_GEMV_DIAGNOSTIC_OUTPUT \
  PIM_STAGE512_NATIVE_GEMV=1 PIM_TRACE_DRIVER_ROI=1 \
  "$pin/pin" -t "$tool" -native_boundaries 1 -functional_only 1 \
  -o "$out/native-pim/functional-only.trace.jsonl" -marker_output "$out/native-pim/functional-only.markers.jsonl" -- \
  "$driver" "${common[@]}" --output "$out/native-pim/workload.json" \
  --routing-output "$out/native-pim/routing.json" --logits-output "$out/native-pim/logits.f32" \
  > "$out/native-pim/stdout.log" 2> "$out/native-pim/stderr.log"
phase=compare
python3 "$stack/scripts/check_stage513_numeric.py" "$out" "$pilot"
phase=complete
