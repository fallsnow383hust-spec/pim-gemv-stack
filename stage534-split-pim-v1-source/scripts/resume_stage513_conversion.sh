#!/usr/bin/env bash
set -euo pipefail
[[ $# == 2 ]] || exit 2
root=$(realpath "$1")
llama=$(realpath "$2")
[[ ! -e "$root/DeepSeek-R1-Distill-Qwen-1.5B-BF16.gguf" ]] || exit 2
echo "58858233513d76b8703e72eed6ce16807b523328188e13329257fb9594462945  $root/hf/model.safetensors" | sha256sum -c -
"$root/venv/bin/pip" install --only-binary=:all: 'numpy>=2.3.5' \
  'sentencepiece>=0.1.98,<0.3.0' transformers==4.57.6 'gguf>=0.1.0' 'protobuf>=4.21.0,<5.0.0'
"$root/venv/bin/pip" freeze > "$root/conversion-environment.txt"
"$root/venv/bin/python" "$llama/convert_hf_to_gguf.py" "$root/hf" \
  --outfile "$root/DeepSeek-R1-Distill-Qwen-1.5B-BF16.gguf" --outtype bf16
sha256sum "$root/DeepSeek-R1-Distill-Qwen-1.5B-BF16.gguf" > "$root/model.sha256"
echo MODEL_PREPARATION_COMPLETE
