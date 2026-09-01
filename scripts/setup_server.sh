#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_DIR="${VENV_DIR:-${ROOT_DIR}/.venv}"

"${PYTHON_BIN}" -m venv "${VENV_DIR}"
"${VENV_DIR}/bin/python" -m pip install --upgrade pip
"${VENV_DIR}/bin/python" -m pip install -e "${ROOT_DIR}"
"${VENV_DIR}/bin/python" -m unittest discover -s "${ROOT_DIR}/tests" -v

printf '\nServer environment is ready. Activate and generate traces with:\n'
printf '  source %s/bin/activate\n' "${VENV_DIR}"
printf '  bash scripts/generate_server_traces.sh\n'
