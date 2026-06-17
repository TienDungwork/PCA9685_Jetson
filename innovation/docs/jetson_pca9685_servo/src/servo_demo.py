import argparse
import time

from src.pca9685_controller import PCA9685ServoController


def parse_args():
    parser = argparse.ArgumentParser(description="PCA9685 servo demo on Jetson")
    parser.add_argument("--channel", type=int, default=0, help="Servo channel (0..15)")
    parser.add_argument("--address", type=lambda x: int(x, 0), default=0x40, help="I2C address, example: 0x40")
    parser.add_argument("--bus", type=int, default=1, help="I2C bus number (Jetson often uses 1)")
    parser.add_argument("--hold", type=float, default=1.0, help="Hold time per angle in seconds")
    return parser.parse_args()


def main():
    args = parse_args()
    controller = PCA9685ServoController(bus_num=args.bus, channels=16, address=args.address, frequency=50)
    print(f"Starting demo: channel={args.channel}, address={hex(args.address)}, bus={args.bus}")
    print(f"Backend: {controller.backend}")
    if controller.backend == "smbus2":
        print("ServoKit unavailable, using smbus2 fallback.")
    angles = [0, 45, 90, 135, 180, 90]

    try:
        for angle in angles:
            print(f"Move servo channel {args.channel} -> {angle} deg")
            controller.set_angle(args.channel, angle)
            time.sleep(args.hold)
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
    finally:
        controller.release(args.channel)
        controller.close()
        print("Servo released. Done.")


if __name__ == "__main__":
    main()
