#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 6 ]]; then
  echo "usage: $0 <driver> <diagnostic-driver> <BF16.gguf> <prompt.txt> <new-output-dir> <cpu-id>" >&2
  exit 2
fi
stack_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
driver=$(realpath "$1")
diagnostic_driver=$(realpath "$2")
model=$(realpath "$3")
prompt=$(realpath "$4")
output=$(realpath -m "$5")
cpu=$6
[[ $cpu =~ ^[0-9]+$ && ! -e "$output" ]] || { echo "require CPU ID and a new output directory" >&2; exit 2; }
mkdir -p "$output"
sha256sum "$driver" "$diagnostic_driver" "$model" "$prompt" > "$output/input.sha256"
run_case() {
  local name=$1 executable=$2
  shift 2
  mkdir "$output/$name"
  taskset -c "$cpu" "$executable" --model "$model" --prompt-file "$prompt" \
    --output "$output/$name/workload.json" --routing-output "$output/$name/routing.json" \
    "$@" > "$output/$name/stdout.log" 2> "$output/$name/stderr.log"
}
run_case smoke-amx "$driver" --warmup 1 --measured 2 --logits-output "$output/smoke-amx/logits.f32"
run_case full-amx "$driver" --warmup 8 --measured 32
run_case full-reference "$driver" --warmup 8 --measured 32 --reference-gemm
# Explicit diagnostic mode: save exactly the native smoke's consumed inputs.
python3 - "$output" <<'PY'
import json,pathlib,sys
p=pathlib.Path(sys.argv[1])
w=json.loads((p/'smoke-amx/workload.json').read_text())
with (p/'teacher-smoke.ids').open('x') as out:
    out.write(' '.join(map(str,w['decode_input_token_ids']))+'\n')
PY
run_case teacher-amx "$driver" --warmup 1 --measured 2 \
  --teacher-forcing-file "$output/teacher-smoke.ids" --logits-output "$output/teacher-amx/logits.f32"
run_case teacher-reference "$driver" --warmup 1 --measured 2 --reference-gemm \
  --teacher-forcing-file "$output/teacher-smoke.ids" --logits-output "$output/teacher-reference/logits.f32"
numerical_status=0
python3 "$stack_root/scripts/check_stage510_native.py" "$output/teacher-amx" "$output/teacher-reference" \
  "$output/logits-comparison.json" || numerical_status=$?
run_case diagnostic-amx "$diagnostic_driver" --warmup 1 --measured 2 --validate-amx-kernels \
  --teacher-forcing-file "$output/teacher-smoke.ids" --logits-output "$output/diagnostic-amx/logits.f32"
python3 "$stack_root/scripts/summarize_stage510_native.py" "$output" "$output/results.json"
[[ $numerical_status -eq 0 ]] || exit "$numerical_status"
python3 - "$output/results.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]))
raise SystemExit(0 if r['greedy_trajectory_equal'] else 1)
PY
