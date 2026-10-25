#!/usr/bin/env bash
set -euo pipefail
[[ $# == 2 ]] || { echo 'usage: prepare_stage513_model.sh <new-work-root> <pinned-llama-source>'; exit 2; }
root=$(realpath -m "$1")
llama=$(realpath "$2")
[[ ! -e "$root" ]] || { echo 'refusing existing model preparation directory'; exit 2; }
mkdir -p "$root/hf"
revision=ad9f0ae0864d7fbcd1cd905e3c6c5b069cc8b562
repo=deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B
# Official host was unreachable from this host. Mirror transport is explicit;
# pin the revision and check the LFS content hash before conversion.
endpoint=https://hf-mirror.com
for name in config.json tokenizer.json tokenizer_config.json generation_config.json LICENSE README.md model.safetensors; do
  curl -fL --retry 3 --connect-timeout 15 --max-time 3600 \
    "$endpoint/$repo/resolve/$revision/$name?download=true" -o "$root/hf/$name.partial"
  mv -- "$root/hf/$name.partial" "$root/hf/$name"
done
echo "58858233513d76b8703e72eed6ce16807b523328188e13329257fb9594462945  $root/hf/model.safetensors" | sha256sum -c -
sha256sum "$root"/hf/* > "$root/inputs.sha256"
python3 -m venv --system-site-packages "$root/venv"
"$root/venv/bin/pip" install --index-url https://download.pytorch.org/whl/cpu torch==2.11.0
# Upstream's numpy~=2.2.6 has no Python 3.14 wheel. Keep the converter and
# transformers pinned; use a supported binary NumPy and record exact versions.
"$root/venv/bin/pip" install --only-binary=:all: 'numpy>=2.3.5' \
  'sentencepiece>=0.1.98,<0.3.0' transformers==4.57.6 'gguf>=0.1.0' 'protobuf>=4.21.0,<5.0.0'
"$root/venv/bin/pip" freeze > "$root/conversion-environment.txt"
"$root/venv/bin/python" "$llama/convert_hf_to_gguf.py" "$root/hf" \
  --outfile "$root/DeepSeek-R1-Distill-Qwen-1.5B-BF16.gguf" --outtype bf16
sha256sum "$root/DeepSeek-R1-Distill-Qwen-1.5B-BF16.gguf" > "$root/model.sha256"
echo MODEL_PREPARATION_COMPLETE
