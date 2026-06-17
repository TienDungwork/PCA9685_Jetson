#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"
source .venv/bin/activate
python scripts/safe_servo_move.py --joint CH_5 --angle "${1:?usage: move_ch5.sh <angle>}" "${@:2}"
