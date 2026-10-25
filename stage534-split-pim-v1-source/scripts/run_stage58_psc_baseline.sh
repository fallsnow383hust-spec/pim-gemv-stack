#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
"${PYTHON_BIN}" -m pimstack.stage5_psc_baseline \
  --champsim "${1:?Pass the existing patched ChampSim worktree}" \
  --deps "${2:?Pass the existing vcpkg dependency prefix}" \
  --trace "${3:?Pass the original SmolLM2 mixed trace}" \
  --output "${4:-reports/stage5-psc-baseline}" \
  --artifacts "${5:-artifacts/stage5-psc-baseline}"
