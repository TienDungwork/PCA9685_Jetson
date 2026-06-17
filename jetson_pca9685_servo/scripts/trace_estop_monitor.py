#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from typing import Dict, Tuple

import requests
from smbus2 import SMBus


LED0_ON_L = 0x06


def ts() -> str:
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


def read_channel_pwm(bus: SMBus, address: int, channel: int) -> Tuple[int, int, bool, bool]:
    base = LED0_ON_L + 4 * channel
    on_l = bus.read_byte_data(address, base)
    on_h = bus.read_byte_data(address, base + 1)
    off_l = bus.read_byte_data(address, base + 2)
    off_h = bus.read_byte_data(address, base + 3)

    full_on = bool(on_h & 0x10)
    full_off = bool(off_h & 0x10)
    on_tick = ((on_h & 0x0F) << 8) | on_l
    off_tick = ((off_h & 0x0F) << 8) | off_l
    return on_tick, off_tick, full_on, full_off


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Trace API state vs PCA9685 PWM to prove whether motion comes from API or external writer"
    )
    p.add_argument("--api", default="http://127.0.0.1:8000", help="Servo API base URL")
    p.add_argument("--bus", type=int, default=1, help="I2C bus number")
    p.add_argument("--address", type=lambda x: int(x, 0), default=0x40, help="PCA9685 I2C address (e.g. 0x40)")
    p.add_argument("--interval", type=float, default=0.1, help="Polling interval in seconds")
    p.add_argument("--duration", type=float, default=60.0, help="Total trace duration in seconds")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    session = requests.Session()
    session.headers.update({"Connection": "close"})

    prev_api: Dict | None = None
    prev_pwm: Dict[str, Tuple[int, int, bool, bool]] = {}

    end_at = time.time() + max(0.1, args.duration)
    print(f"[{ts()}] trace start api={args.api} bus={args.bus} address={hex(args.address)}")

    with SMBus(args.bus) as bus:
        while time.time() < end_at:
            api_data = None
            api_err = None
            try:
                resp = session.get(f"{args.api}/joints", timeout=1.2)
                resp.raise_for_status()
                api_data = resp.json()
            except Exception as exc:  # noqa: BLE001
                api_err = str(exc)

            if api_err:
                print(f"[{ts()}] API_ERR {api_err}")
                time.sleep(args.interval)
                continue

            joints = (api_data or {}).get("joints", {})
            emergency = bool((api_data or {}).get("emergency_stopped", False))

            if prev_api is None or emergency != bool(prev_api.get("emergency_stopped", False)):
                print(f"[{ts()}] API emergency_stopped={emergency}")

            for joint_name, cfg in joints.items():
                ch = int(cfg["channel"])
                angle = cfg.get("angle")
                pwm = read_channel_pwm(bus, args.address, ch)
                prev = prev_pwm.get(joint_name)
                if prev is None or prev != pwm:
                    on_tick, off_tick, full_on, full_off = pwm
                    print(
                        f"[{ts()}] PWM {joint_name}(ch{ch}) on={on_tick} off={off_tick} "
                        f"full_on={full_on} full_off={full_off} angle={angle}"
                    )

                # Heuristic: if E-stop is active + API says released (angle=None),
                # but channel keeps outputting non-off PWM, likely external write.
                on_tick, off_tick, full_on, full_off = pwm
                released = angle is None
                appears_off = (full_off is True) or ((not full_on) and on_tick == 0 and off_tick == 0)
                if emergency and released and not appears_off:
                    print(
                        f"[{ts()}] SUSPECT {joint_name}: e-stop/released but PWM active "
                        f"(on={on_tick}, off={off_tick}, full_off={full_off})"
                    )

                prev_pwm[joint_name] = pwm

            prev_api = api_data
            time.sleep(args.interval)

    summary = {
        "done": True,
        "duration_s": args.duration,
        "api": args.api,
        "bus": args.bus,
        "address": hex(args.address),
    }
    print(f"[{ts()}] trace end {json.dumps(summary)}")


if __name__ == "__main__":
    main()
