#!/usr/bin/env bash
set -euo pipefail
[[ $# == 3 ]] || { echo 'usage: build_stage513_capture.sh <pinned-llama-repository> <new-root> <pin-root>'; exit 2; }
stack=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source_repo=$(realpath "$1")
root=$(realpath -m "$2")
pin=$(realpath "$3")
[[ ! -e "$root" ]] || { echo 'refusing existing build root'; exit 2; }
mkdir -p "$root"
git clone --shared --no-checkout "$source_repo" "$root/llama.cpp-stage512-clean"
git -C "$root/llama.cpp-stage512-clean" checkout --detach 930e2fa5995789efbf249a8bf61325bb626e417b
for patch in llama-stage5.patch llama-stage510.patch stage512/llama-stage512.patch stage512/llama-stage513-clean.patch; do
  git -C "$root/llama.cpp-stage512-clean" apply --recount --check "$stack/integrations/llama_cpp/$patch"
  git -C "$root/llama.cpp-stage512-clean" apply --recount "$stack/integrations/llama_cpp/$patch"
done
cmake -S "$stack/integrations/llama_cpp/stage513" -B "$root/llama-build" \
  -DCMAKE_BUILD_TYPE=Release -DSTAGE512_LLAMA_SOURCE="$root/llama.cpp-stage512-clean"
cmake --build "$root/llama-build" --target stage510-decode -j 4
make -C "$stack/integrations/champsim" PIN_ROOT="$pin" obj-intel64/pim_mix_tracer_v12.so -j 2
g++ -std=c++17 -O2 -mavx512f -fno-pie -no-pie -Wl,--export-dynamic \
  -I"$stack/integrations/pim_native" -I"$stack/stage5" \
  "$stack/integrations/pim_native/clean_capture_probe.cpp" "$stack/integrations/pim_native/gemv.S" \
  -o "$root/clean-capture-probe"
cpu=$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')
if "$root/clean-capture-probe"; then echo 'bare NOP probe unexpectedly accepted'; exit 2; fi
taskset -c "$cpu" "$pin/pin" -t "$stack/integrations/champsim/obj-intel64/pim_mix_tracer_v12.so" \
  -native_boundaries 1 -o "$root/probe.jsonl" -marker_output "$root/probe.markers.jsonl" \
  -- "$root/clean-capture-probe"
cd "$stack"
python3 -m pimstack.native_pim_trace --native-trace "$root/probe.jsonl" \
  --markers "$root/probe.markers.jsonl" --output "$root/probe.mixed.jsonl" > "$root/probe-conversion.json"
echo STAGE513_BUILD_AND_PROBE_COMPLETE
