#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source /home/atin/DUY/bin/activate
export PYTHONPATH="${ROOT}/docs/pose/_____duymmpose:${ROOT}"
# Desktop session on Jetson — adjust if needed (e.g. SSH with X forwarding).
export DISPLAY="${DISPLAY:-:0}"

# OpenMMLab + Jetson PyTorch are built against NumPy 1.x; NumPy 2.x breaks mmcv/matplotlib.
if ! python3 -c "import numpy; assert numpy.__version__.startswith('1.')" 2>/dev/null; then
  echo "[run_app] Incompatible NumPy detected — installing numpy==1.26.4 ..."
  pip3 install --user 'numpy==1.26.4'
fi

cd "$ROOT"
exec python3 main.py "$@"
 