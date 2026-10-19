#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"
PYTHON_BIN="${PYTHON_BIN:-${ROOT_DIR}/.venv/bin/python}"
if [[ ! -x "${PYTHON_BIN}" ]]; then
    PYTHON_BIN=python3
fi
"${PYTHON_BIN}" -m pimstack experiment --stage 1 \
    --output "${1:-reports/stage1-server}" --artifacts "${2:-artifacts/stage1-server}"
