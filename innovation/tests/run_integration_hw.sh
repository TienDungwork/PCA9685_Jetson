#!/usr/bin/env bash
# Integration HW smoke — DUY activate + system python3 (avoid DUY torch py3.8 on PYTHONPATH).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=/dev/null
source /home/atin/DUY/bin/activate
export PYTHONPATH="${ROOT}/docs/pose/_____duymmpose:${ROOT}"
cd "$ROOT"
exec python3 tests/integration_hw_smoke.py "$@"
