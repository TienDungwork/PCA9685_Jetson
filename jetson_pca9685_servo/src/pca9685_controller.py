from adafruit_servokit import ServoKit


class PCA9685ServoController:
    """Control standard servos via PCA9685 using adafruit_servokit."""

    def __init__(self, bus_num=1, channels=16, address=0x40, frequency=50):
        if channels != 16:
            raise ValueError("This controller supports PCA9685 with 16 channels")
        _ = bus_num  # Kept for API compatibility with existing call sites.
        self.backend = "servokit"
        self.kit = ServoKit(channels=channels, address=address, frequency=frequency)

    def set_angle(self, channel: int, angle: float, min_us=500, max_us=2500, max_angle=180) -> None:
        if not 0 <= channel <= 15:
            raise ValueError("channel must be in range 0..15")

        clamped = max(0.0, min(float(max_angle), float(angle)))
        self.kit.servo[channel].angle = clamped

    def configure_servo(self, channel: int, min_pulse=500, max_pulse=2500, actuation_range=180) -> None:
        if not 0 <= channel <= 15:
            raise ValueError("channel must be in range 0..15")
        self.kit.servo[channel].set_pulse_width_range(min_pulse, max_pulse)
        self.kit.servo[channel].actuation_range = actuation_range

    def release(self, channel: int) -> None:
        if not 0 <= channel <= 15:
            raise ValueError("channel must be in range 0..15")
        self.kit.servo[channel].angle = None

    def close(self) -> None:
        return
