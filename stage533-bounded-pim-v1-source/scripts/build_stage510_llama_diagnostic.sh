#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 2 ]]; then
  echo "usage: $0 <fresh-dedicated-pinned-llama-checkout> <new-diagnostic-build-dir>" >&2
  exit 2
fi
stack_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
llama_source=$(realpath "$1")
build_dir=$(realpath -m "$2")
[[ $(git -C "$llama_source" rev-parse HEAD) == 930e2fa5995789efbf249a8bf61325bb626e417b ]] || exit 2
[[ ! -e "$build_dir" ]] || { echo "refusing existing diagnostic build directory" >&2; exit 2; }
[[ -z $(git -C "$llama_source" status --porcelain) ]] || {
  echo "diagnostic builder requires a fresh dedicated source checkout" >&2; exit 2;
}
for patch in llama-stage5.patch llama-stage510.patch llama-stage510-diagnostic.patch; do
  git -C "$llama_source" apply --check "$stack_root/integrations/llama_cpp/$patch"
  git -C "$llama_source" apply "$stack_root/integrations/llama_cpp/$patch"
done
cmake -S "$stack_root/integrations/llama_cpp" -B "$build_dir" \
  -DCMAKE_BUILD_TYPE=Release -DSTAGE510_LLAMA_SOURCE="$llama_source" -DSTAGE510_DIAGNOSTIC=ON
cmake --build "$build_dir" --target stage510-decode -j "${STAGE510_BUILD_JOBS:-8}"
