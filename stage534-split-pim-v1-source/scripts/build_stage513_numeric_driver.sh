#!/usr/bin/env bash
# New diagnostic executable; link the EXACT already-captured clean libraries.
# Do not rebuild/replace the capture binary, libraries, or Pin tool.
set -euo pipefail
[[ $# == 3 ]] || { echo 'usage: build_stage513_numeric_driver.sh <clean-llama-source> <clean-llama-build/stage512/stage510> <new-executable>'; exit 2; }
stack=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
llama=$(realpath "$1"); libraries=$(realpath "$2"); output=$(realpath -m "$3")
[[ ! -e "$output" ]] || exit 2
cd "$libraries"
g++ -O3 -std=c++17 -no-pie -Wl,--export-dynamic \
  -DPIM_TRACE_STAGE513=1 -DPIM_STAGE513_NUMERIC_DIAGNOSTIC=1 \
  -I"$llama/include" -I"$llama/ggml/include" -I"$stack/stage5" \
  -I"$stack/integrations/llama_cpp" -I"$stack/integrations/llama_cpp/stage510_amx" \
  -I"$stack/integrations/pim_native" \
  "$stack/integrations/llama_cpp/stage510_decode.cpp" -o "$output" \
  llama/src/libllama.a llama/ggml/src/libggml-cpu.a llama/ggml/src/libggml.a \
  llama/ggml/src/libggml-cpu.a llama/ggml/src/libggml-base.a -lm -ldl
sha256sum "$output" llama/src/libllama.a llama/ggml/src/libggml-cpu.a \
  llama/ggml/src/libggml.a llama/ggml/src/libggml-base.a
