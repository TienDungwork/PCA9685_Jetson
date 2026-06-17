import argparse
import time

from src.pca9685_controller import PCA9685ServoController


def parse_args():
    parser = argparse.ArgumentParser(description="Diagnose PCA9685 servo channel/power quickly")
    parser.add_argument("--address", type=lambda x: int(x, 0), default=0x40, help="I2C address, example: 0x40")
    parser.add_argument("--bus", type=int, default=1, help="I2C bus number")
    parser.add_argument("--start", type=int, default=0, help="Start channel (0..15)")
    parser.add_argument("--end", type=int, default=15, help="End channel (0..15)")
    parser.add_argument("--hold", type=float, default=1.5, help="Hold time for each position")
    parser.add_argument("--min-us", type=int, default=500, help="Servo min pulse width")
    parser.add_argument("--max-us", type=int, default=2500, help="Servo max pulse width")
    parser.add_argument(
        "--keep",
        action="store_true",
        help="Keep last angle, do not release after test (useful for visual verification)",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    start = max(0, min(15, args.start))
    end = max(0, min(15, args.end))
    if start > end:
        start, end = end, start

    controller = PCA9685ServoController(bus_num=args.bus, channels=16, address=args.address, frequency=50)
    print(f"Backend={controller.backend}, address={hex(args.address)}, bus={args.bus}")
    print(f"Testing channels {start}..{end}")

    try:
        for ch in range(start, end + 1):
            controller.configure_servo(ch, min_pulse=args.min_us, max_pulse=args.max_us, actuation_range=180)
            print(f"\nChannel {ch}: 0 -> 90 -> 180")
            for angle in (0, 90, 180):
                print(f"  angle {angle}")
                controller.set_angle(ch, angle)
                time.sleep(args.hold)
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
    finally:
        if not args.keep:
            for ch in range(start, end + 1):
                controller.release(ch)
            print("Released tested channels.")
        else:
            print("Keeping last angle for visual check.")
        controller.close()


if __name__ == "__main__":
    main()
