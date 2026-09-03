#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-${ROOT_DIR}/.venv/bin/python}"
CONFIG="${1:-${ROOT_DIR}/configs/xeon6_trace_suite.json}"
PROFILE_OUT="${2:-${ROOT_DIR}/artifacts/server_runs/xeon6_traces_v6/server_profile.txt}"

cd "${ROOT_DIR}"
mkdir -p "$(dirname "${PROFILE_OUT}")"
bash "${ROOT_DIR}/scripts/collect_server_profile.sh" "${PROFILE_OUT}"
"${PYTHON_BIN}" -m pimstack suite --config "${CONFIG}"

printf '\nGenerated trace bundles. Inspect each *.pim.s beside its *.jsonl trace.\n'
