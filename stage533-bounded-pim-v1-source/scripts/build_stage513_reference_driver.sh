#!/usr/bin/env bash
# Reuse the previously validated CPU/AMX reference libraries without changing
# them; only add the explicit KV dtype option to a new reference executable.
set -euo pipefail
[[ $# == 3 ]] || { echo 'usage: build_stage513_reference_driver.sh <pinned-llama-source> <stage512-build/stage510> <new-executable>'; exit 2; }
stack=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
llama=$(realpath "$1"); libraries=$(realpath "$2"); output=$(realpath -m "$3")
[[ ! -e "$output" ]] || exit 2
cd "$libraries"
g++ -O3 -std=c++17 -no-pie -Wl,--export-dynamic \
  -I"$llama/include" -I"$llama/ggml/include" -I"$stack/stage5" \
  -I"$stack/integrations/llama_cpp" -I"$stack/integrations/llama_cpp/stage510_amx" \
  "$stack/integrations/llama_cpp/stage510_decode.cpp" -o "$output" \
  llama/src/libllama.a llama/ggml/src/libggml-cpu.a llama/ggml/src/libggml.a \
  llama/ggml/src/libggml-cpu.a llama/ggml/src/libggml-base.a -lm -ldl
sha256sum "$output" llama/src/libllama.a llama/ggml/src/libggml-cpu.a \
  llama/ggml/src/libggml.a llama/ggml/src/libggml-base.a
