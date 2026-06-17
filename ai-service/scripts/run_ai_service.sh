#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Use active python (e.g. innovation/env) when available, else local .venv.
if command -v python >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python)"
elif [[ -x "${ROOT_DIR}/.venv/bin/python" ]]; then
  PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"
else
  echo "No python found. Activate env first:"
  echo "  source /home/atin/ntiendung/innovation/env/bin/activate"
  exit 1
fi

# Jetson Orin Nano Super needs explicit model for Jetson.GPIO + Blinka.
export JETSON_MODEL_NAME="${JETSON_MODEL_NAME:-JETSON_ORIN_NANO}"
export BLINKA_FORCEBOARD="${BLINKA_FORCEBOARD:-JETSON_ORIN_NANO}"

cd "${ROOT_DIR}"
exec "${PYTHON_BIN}" main.py "$@"
