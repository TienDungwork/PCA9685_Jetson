#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

if [[ ! -d ".venv" ]]; then
  echo "Creating Python virtual environment..."
  python3 -m venv .venv
fi

source .venv/bin/activate
pip install -r requirements.txt

echo "Scanning I2C bus 1..."
sudo i2cdetect -y -r 1 || true

python scripts/safe_servo_move.py --joint CH_5 --angle 120 --address 0x40 --bus 1
