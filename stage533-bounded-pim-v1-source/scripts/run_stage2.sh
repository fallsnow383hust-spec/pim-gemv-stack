#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"
PYTHON_BIN="${PYTHON_BIN:-${ROOT_DIR}/.venv/bin/python}"
if [[ ! -x "${PYTHON_BIN}" ]]; then
    PYTHON_BIN=python3
fi
CHAMPSIM_DIR="${1:?Usage: bash scripts/run_stage2.sh /absolute/ChampSim-pim-mmu-stage2 [report-dir] [artifact-dir]}"
"${PYTHON_BIN}" -m pimstack experiment --stage 2 --champsim-root "${CHAMPSIM_DIR}" \
    --output "${2:-reports/stage2-server}" --artifacts "${3:-artifacts/stage2-server}"
