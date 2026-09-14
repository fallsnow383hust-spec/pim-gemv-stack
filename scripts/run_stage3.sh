#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"
PYTHON_BIN="${PYTHON_BIN:-${ROOT_DIR}/.venv/bin/python}"
if [[ ! -x "${PYTHON_BIN}" ]]; then PYTHON_BIN=python3; fi
CHAMPSIM_DIR="${1:?Usage: bash scripts/run_stage3.sh /absolute/ChampSim-pim-stage3 /absolute/vcpkg_installed/x64-linux [reports] [artifacts]}"
DEPS_DIR="${2:?Pass the existing vcpkg dependency prefix}"
"${PYTHON_BIN}" -m pimstack experiment --stage 3 --champsim-root "${CHAMPSIM_DIR}" --champsim-deps "${DEPS_DIR}" \
  --output "${3:-reports/stage3-server}" --artifacts "${4:-artifacts/stage3-server}"
