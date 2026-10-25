#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 2 ]]; then
  echo "usage: $0 <dedicated-pinned-llama-checkout> <new-build-dir>" >&2
  exit 2
fi
stack_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
llama_source=$(realpath "$1")
build_dir=$(realpath -m "$2")
expected=930e2fa5995789efbf249a8bf61325bb626e417b
[[ $(git -C "$llama_source" rev-parse HEAD) == "$expected" ]] || {
  echo "refusing unsupported llama.cpp revision" >&2; exit 2;
}
stage5_patch="$stack_root/integrations/llama_cpp/llama-stage5.patch"
stage510_patch="$stack_root/integrations/llama_cpp/llama-stage510.patch"
if git -C "$llama_source" apply --reverse --check "$stage510_patch" 2>/dev/null; then
  echo "Stage 5.10 additive patch already applied"
else
  if ! git -C "$llama_source" apply --reverse --check "$stage5_patch" 2>/dev/null; then
    git -C "$llama_source" apply --check "$stage5_patch"
    git -C "$llama_source" apply "$stage5_patch"
  fi
  git -C "$llama_source" apply --check "$stage510_patch"
  git -C "$llama_source" apply "$stage510_patch"
fi
cmake -S "$stack_root/integrations/llama_cpp" -B "$build_dir" \
  -DCMAKE_BUILD_TYPE=Release -DSTAGE510_LLAMA_SOURCE="$llama_source"
cmake --build "$build_dir" --target stage510-decode -j "${STAGE510_BUILD_JOBS:-8}"
printf 'driver=%s/stage510-decode\n' "$build_dir"
