#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
"${PYTHON_BIN}" -m pimstack.stage5_row_major \
  --champsim "${1:?Pass the existing patched ChampSim worktree}" \
  --deps "${2:?Pass the existing vcpkg dependency prefix}" \
  --trace "${3:?Pass the original SmolLM2 mixed trace}" \
  --markers "${4:?Pass the original SmolLM2 marker sidecar}" \
  --output "${5:-reports/stage5-row-major}" \
  --artifacts "${6:-artifacts/stage5-row-major}"
