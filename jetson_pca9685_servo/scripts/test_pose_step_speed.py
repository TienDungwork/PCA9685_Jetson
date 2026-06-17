#!/usr/bin/env python3
"""Test di chuyển servo deu tung nac co dinh giua 2 pose.

QUAN TRONG: file test nay DOC LAP voi ma nguon du an (khong import src/...).
No CHI dung truc tiep thu vien adafruit (adafruit_servokit.ServoKit) de dieu
khien servo, va doc vi tri pose tu data/servo_profiles.json bang json chuan.

Muc dich: kiem tra xung dien ra co deu khong khi di tu pose nay sang pose khac
(mac dinh: start_pose <-> pre_stop_pose) theo buoc goc co dinh (mac dinh 2 do
moi nac), thay cho _move_smooth dang bi xung khong deu.

Cach hoat dong:
  - Dat servo truc tiep ve "from" pose de co vi tri goc da biet.
  - Di deu sang "to" pose: moi tick moi joint tien dung step_deg cho toi dich.
  - Van toc goc = step_deg / step_delay_s (deu nhau giua cac nac).

API adafruit duoc dung:
  - ServoKit(channels=16, address=..., frequency=...)
  - kit.servo[ch].set_pulse_width_range(min_us, max_us)
  - kit.servo[ch].actuation_range = ...
  - kit.servo[ch].angle = value   (gan None de nha servo)

Vi du giong yeu cau (10 -> 100, moi lan 2 do):
  python3 scripts/test_pose_step_speed.py --from start_pose --to pre_stop_pose \
      --step-deg 2 --step-delay-ms 20
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Dict, List, Tuple

from adafruit_servokit import ServoKit

ROOT_DIR = Path(__file__).resolve().parents[1]
PROFILE_STORE_PATH = ROOT_DIR / "data" / "servo_profiles.json"

# Cau hinh joint nhung truc tiep trong file test (khong import src.config),
# de file test khong phu thuoc ma nguon du an. Phai khop voi phan cung thuc te.
# name -> (channel, min_angle, max_angle, min_pulse_us, max_pulse_us, actuation_range)
JOINTS: Dict[str, dict] = {
    "CH_0": {"channel": 4, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
    "CH_1": {"channel": 7, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
    "CH_2": {"channel": 8, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
    "CH_3": {"channel": 11, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
    "CH_4": {"channel": 12, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
    "CH_5": {"channel": 15, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Test di chuyen servo deu tung nac co dinh giua 2 pose (chi dung adafruit_servokit)",
    )
    p.add_argument("--from", dest="from_pose", default="start_pose", help="Pose xuat phat")
    p.add_argument("--to", dest="to_pose", default="pre_stop_pose", help="Pose dich")
    p.add_argument("--step-deg", type=float, default=2.0, help="Buoc goc moi nac (do)")
    p.add_argument(
        "--step-delay-ms",
        type=int,
        default=20,
        help="Thoi gian nghi moi nac (ms). Bo qua neu co --speed-dps",
    )
    p.add_argument(
        "--speed-dps",
        type=float,
        default=None,
        help="Toc do mong muon (do/giay). Neu dat, delay = step_deg / speed_dps",
    )
    p.add_argument("--cycles", type=int, default=1, help="So lan di-ve (from->to->from)")
    p.add_argument("--hold-s", type=float, default=0.5, help="Dung giu tai moi pose (giay)")
    p.add_argument(
        "--hold",
        action="append",
        default=None,
        help="Joint giu CO DINH (khong di chuyen), lap lai duoc. Mac dinh: CH_0",
    )
    p.add_argument(
        "--hold-pose",
        default=None,
        help="Pose lay goc de giu joint co dinh. Mac dinh: pose --to (pre_stop_pose)",
    )
    p.add_argument("--no-return", action="store_true", help="Chi di from->to, khong quay lai")
    p.add_argument("--release-at-end", action="store_true", help="Nha toan bo servo khi ket thuc")
    p.add_argument(
        "--no-safety-limits",
        action="store_true",
        help="Bo qua gioi han calibration/layout (chi dung gioi han joint goc)",
    )
    p.add_argument(
        "--address",
        type=lambda value: int(value, 0),
        default=0x40,
        help="PCA9685 I2C address, e.g. 0x40",
    )
    p.add_argument("--frequency", type=int, default=50, help="PWM frequency (Hz)")
    return p.parse_args()


def load_profiles() -> dict:
    if not PROFILE_STORE_PATH.exists():
        raise SystemExit(f"[error] khong tim thay file profile: {PROFILE_STORE_PATH}")
    try:
        data = json.loads(PROFILE_STORE_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"[error] file profile khong hop le: {exc}")
    return data if isinstance(data, dict) else {}


def effective_limits(
    joint_name: str,
    layouts: Dict[str, dict],
    calibrations: Dict[str, dict],
    use_safety: bool,
) -> Tuple[float, float]:
    """Gioi han an toan = config joint giao voi layout/calibration dang bat."""
    cfg = JOINTS[joint_name]
    low = float(cfg["min_angle"])
    high = float(cfg["max_angle"])

    if use_safety:
        layout = layouts.get(joint_name) if isinstance(layouts, dict) else None
        if isinstance(layout, dict) and bool(layout.get("enabled", False)):
            try:
                low = max(low, float(layout.get("min_angle", low)))
                high = min(high, float(layout.get("max_angle", high)))
            except (TypeError, ValueError):
                pass

        cal = calibrations.get(joint_name) if isinstance(calibrations, dict) else None
        if isinstance(cal, dict) and cal.get("enabled", True):
            try:
                low = max(low, float(cal.get("min_angle", low)))
                high = min(high, float(cal.get("max_angle", high)))
            except (TypeError, ValueError):
                pass

    if low > high:
        low, high = high, low
    return low, high


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def load_pose_angles(
    poses: Dict[str, dict],
    pose_name: str,
    limits: Dict[str, Tuple[float, float]],
) -> Dict[str, float]:
    pose = poses.get(pose_name)
    if not isinstance(pose, dict):
        raise SystemExit(f"[error] pose not found: {pose_name}")
    raw = pose.get("angles", {})
    if not isinstance(raw, dict) or not raw:
        raise SystemExit(f"[error] pose has no angles: {pose_name}")
    angles: Dict[str, float] = {}
    for name, angle in raw.items():
        if name not in JOINTS:
            print(f"[warn] bo qua joint khong xac dinh trong pose '{pose_name}': {name}")
            continue
        low, high = limits[name]
        bounded = clamp(float(angle), low, high)
        if bounded != float(angle):
            print(f"[safe] {pose_name}.{name}: {float(angle):.1f} -> {bounded:.1f} (range {low:.1f}..{high:.1f})")
        angles[name] = bounded
    if not angles:
        raise SystemExit(f"[error] pose '{pose_name}' khong co joint hop le")
    return angles


def apply_direct(kit: ServoKit, angles: Dict[str, float], order: List[str]) -> None:
    for name in order:
        if name not in angles:
            continue
        kit.servo[JOINTS[name]["channel"]].angle = angles[name]


def move_even_step(
    kit: ServoKit,
    start: Dict[str, float],
    target: Dict[str, float],
    order: List[str],
    limits: Dict[str, Tuple[float, float]],
    step_deg: float,
    step_delay_s: float,
) -> None:
    """Di tu start sang target, moi joint tien dung step_deg moi tick.

    Van toc deu vi buoc goc va delay co dinh; nac cuoi tu rut ngan de cham dich.
    """
    names = [n for n in order if n in target and n in start]
    current = {n: float(start[n]) for n in names}
    direction = {n: (1.0 if target[n] >= current[n] else -1.0) for n in names}

    max_delta = max((abs(target[n] - current[n]) for n in names), default=0.0)
    if max_delta <= 1e-6 or step_deg <= 0:
        apply_direct(kit, target, order)
        return

    total_ticks = int(max_delta // step_deg)
    if max_delta - total_ticks * step_deg > 1e-6:
        total_ticks += 1

    for _ in range(total_ticks):
        for n in names:
            remaining = abs(target[n] - current[n])
            if remaining <= 1e-6:
                continue
            step = min(step_deg, remaining)
            current[n] += direction[n] * step
            low, high = limits[n]
            current[n] = clamp(current[n], low, high)
            kit.servo[JOINTS[n]["channel"]].angle = current[n]
        if step_delay_s > 0:
            time.sleep(step_delay_s)

    # Bao dam cham dung target.
    apply_direct(kit, target, order)


def main() -> int:
    args = parse_args()

    if args.step_deg <= 0:
        raise SystemExit("--step-deg phai > 0")

    step_delay_s = max(0.0, args.step_delay_ms / 1000.0)
    if args.speed_dps is not None:
        if args.speed_dps <= 0:
            raise SystemExit("--speed-dps phai > 0")
        step_delay_s = args.step_deg / float(args.speed_dps)

    data = load_profiles()
    poses = data.get("poses", {})
    layouts = data.get("layouts", {})
    calibrations = data.get("calibrations", {})

    use_safety = not args.no_safety_limits
    limits = {name: effective_limits(name, layouts, calibrations, use_safety) for name in JOINTS}

    from_angles = load_pose_angles(poses, args.from_pose, limits)
    to_angles = load_pose_angles(poses, args.to_pose, limits)

    # Joint giu co dinh: mac dinh CH_0, giu o goc trong pose --hold-pose (mac dinh = --to).
    hold_names = args.hold if args.hold is not None else ["CH_0"]
    unknown_hold = [h for h in hold_names if h not in JOINTS]
    if unknown_hold:
        raise SystemExit(f"[error] --hold tham chieu joint khong xac dinh: {unknown_hold}")
    hold_pose_name = args.hold_pose or args.to_pose
    hold_angles: Dict[str, float] = {}
    if hold_names:
        hold_pose_angles = load_pose_angles(poses, hold_pose_name, limits)
        for h in hold_names:
            if h not in hold_pose_angles:
                raise SystemExit(f"[error] joint giu co dinh '{h}' khong co trong pose '{hold_pose_name}'")
            hold_angles[h] = hold_pose_angles[h]

    common = [n for n in JOINTS if n in from_angles and n in to_angles]
    moving = [n for n in common if n not in hold_angles]
    if not moving:
        raise SystemExit("[error] khong con joint nao de di chuyen (sau khi loai joint giu co dinh)")
    order = sorted(moving, key=lambda n: JOINTS[n]["channel"])

    eff_speed = args.step_deg / step_delay_s if step_delay_s > 0 else float("inf")
    print(f"[info] from='{args.from_pose}' -> to='{args.to_pose}'")
    print(f"[info] step={args.step_deg:.1f} deg, delay={step_delay_s * 1000:.0f} ms -> ~{eff_speed:.1f} deg/s")
    if hold_angles:
        held_desc = ", ".join(f"{n}={hold_angles[n]:.1f} (pose '{hold_pose_name}')" for n in sorted(hold_angles))
        print(f"[info] giu co dinh: {held_desc}")
    print(f"[info] joints di chuyen: {', '.join(order)}")
    for n in order:
        print(f"  - {n} (ch {JOINTS[n]['channel']}): {from_angles[n]:.1f} -> {to_angles[n]:.1f}")

    kit = ServoKit(channels=16, address=args.address, frequency=args.frequency)
    for name in order + list(hold_angles):
        cfg = JOINTS[name]
        kit.servo[cfg["channel"]].set_pulse_width_range(cfg["min_pulse"], cfg["max_pulse"])
        kit.servo[cfg["channel"]].actuation_range = cfg["actuation_range"]

    try:
        if hold_angles:
            print("[step] giu cac joint co dinh")
            for name in sorted(hold_angles):
                kit.servo[JOINTS[name]["channel"]].angle = hold_angles[name]

        print(f"[step] dat ve pose goc '{args.from_pose}'")
        apply_direct(kit, from_angles, order)
        if args.hold_s > 0:
            time.sleep(args.hold_s)

        for cycle in range(1, max(1, args.cycles) + 1):
            print(f"[cycle {cycle}] {args.from_pose} -> {args.to_pose}")
            move_even_step(kit, from_angles, to_angles, order, limits, args.step_deg, step_delay_s)
            if args.hold_s > 0:
                time.sleep(args.hold_s)

            if not args.no_return:
                print(f"[cycle {cycle}] {args.to_pose} -> {args.from_pose}")
                move_even_step(kit, to_angles, from_angles, order, limits, args.step_deg, step_delay_s)
                if args.hold_s > 0:
                    time.sleep(args.hold_s)

        if args.release_at_end:
            print("[step] nha toan bo servo")
            for name in order + list(hold_angles):
                kit.servo[JOINTS[name]["channel"]].angle = None

        print("[ok] test hoan tat")
        return 0
    except KeyboardInterrupt:
        print("\n[abort] dung boi nguoi dung (Ctrl+C)")
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"[error] test that bai: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
