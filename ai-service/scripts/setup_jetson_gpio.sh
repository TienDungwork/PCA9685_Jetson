#!/usr/bin/env bash
set -euo pipefail

USER_NAME="${SUDO_USER:-${USER:-atin}}"

echo "Adding ${USER_NAME} to gpio and i2c groups (if not already)..."
sudo usermod -aG gpio,i2c "${USER_NAME}"

echo "Current groups for ${USER_NAME}:"
groups "${USER_NAME}"

echo
echo "GPIO/I2C device permissions:"
ls -la /dev/gpiochip0 /dev/i2c-* 2>/dev/null || true

echo
echo "Done. If groups were just changed, log out and log back in (or reboot)."
echo "Then run liveview with:"
echo "  cd /home/atin/ntiendung/innovation/ai-service"
echo "  python main.py --liveview --liveview-host 0.0.0.0 --liveview-port 8090"
