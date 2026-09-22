#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"
PYTHON_BIN="${PYTHON_BIN:-${ROOT_DIR}/.venv/bin/python}"
if [[ ! -x "${PYTHON_BIN}" ]]; then PYTHON_BIN=python3; fi

CHAMPSIM_DIR="${1:?Usage: bash scripts/run_stage57_pim_sibling_filter.sh /absolute/ChampSim /absolute/vcpkg-prefix /absolute/mixed.jsonl [reports] [artifacts]}"
DEPS_DIR="${2:?Pass the existing vcpkg dependency prefix}"
MIXED_TRACE="${3:?Pass the real pim-mixed-trace-v9 JSONL}"
REPORT_DIR="${4:-reports/stage5-pim-sibling-filter}"
ARTIFACT_DIR="${5:-artifacts/stage5-pim-sibling-filter}"
RESUME_ARGS=()
if [[ "${STAGE57_RESUME:-0}" == "1" ]]; then RESUME_ARGS+=(--resume); fi

"${PYTHON_BIN}" -m pimstack experiment --stage 57 \
  --champsim-root "${CHAMPSIM_DIR}" \
  --champsim-deps "${DEPS_DIR}" \
  --mixed-trace "${MIXED_TRACE}" \
  --pipeline-profile "${ROOT_DIR}/configs/stage5_pim_sibling_filter.json" \
  --workers "${STAGE57_WORKERS:-1}" \
  "${RESUME_ARGS[@]}" \
  --output "${REPORT_DIR}" \
  --artifacts "${ARTIFACT_DIR}"
