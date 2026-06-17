import time

try:
    from adafruit_servokit import ServoKit

    HAS_SERVOKIT = True
except Exception:
    ServoKit = None
    HAS_SERVOKIT = False

from smbus2 import SMBus


class PCA9685ServoController:
    """Control standard servos via PCA9685.

    Preferred backend: adafruit_servokit.
    Fallback backend: direct smbus2 writes.
    """

    MODE1 = 0x00
    PRESCALE = 0xFE
    LED0_ON_L = 0x06

    def __init__(self, bus_num=1, channels=16, address=0x40, frequency=50):
        if channels != 16:
            raise ValueError("This controller supports PCA9685 with 16 channels")
        self.backend = "servokit" if HAS_SERVOKIT else "smbus2"
        self.bus = None
        self.kit = None

        if HAS_SERVOKIT:
            self.kit = ServoKit(channels=channels, address=address, frequency=frequency)
            return

        self.address = address
        self.bus = SMBus(bus_num)
        self._write(self.MODE1, 0x00)
        time.sleep(0.005)
        self.set_pwm_frequency(frequency)

    def _write(self, reg: int, value: int) -> None:
        self.bus.write_byte_data(self.address, reg, value & 0xFF)

    def _read(self, reg: int) -> int:
        return self.bus.read_byte_data(self.address, reg)

    def set_pwm_frequency(self, freq_hz: float) -> None:
        prescale = int(round(25000000.0 / (4096.0 * freq_hz) - 1.0))
        old_mode = self._read(self.MODE1)
        sleep_mode = (old_mode & 0x7F) | 0x10
        self._write(self.MODE1, sleep_mode)
        self._write(self.PRESCALE, prescale)
        self._write(self.MODE1, old_mode)
        time.sleep(0.005)
        self._write(self.MODE1, old_mode | 0xA1)

    def _set_pwm(self, channel: int, on_tick: int, off_tick: int) -> None:
        reg = self.LED0_ON_L + 4 * channel
        self._write(reg, on_tick & 0xFF)
        self._write(reg + 1, (on_tick >> 8) & 0x0F)
        self._write(reg + 2, off_tick & 0xFF)
        self._write(reg + 3, (off_tick >> 8) & 0x0F)

    def set_angle(self, channel: int, angle: float, min_us=500, max_us=2500, max_angle=180) -> None:
        if not 0 <= channel <= 15:
            raise ValueError("channel must be in range 0..15")

        clamped = max(0.0, min(float(max_angle), float(angle)))
        if self.backend == "servokit":
            self.kit.servo[channel].angle = clamped
            return

        pulse_us = min_us + (max_us - min_us) * (clamped / max_angle)
        ticks = int((pulse_us / 20000.0) * 4096.0)  # 50Hz => 20ms period
        ticks = max(0, min(4095, ticks))
        self._set_pwm(channel, 0, ticks)

    def configure_servo(self, channel: int, min_pulse=500, max_pulse=2500, actuation_range=180) -> None:
        if not 0 <= channel <= 15:
            raise ValueError("channel must be in range 0..15")
        if self.backend != "servokit":
            return
        self.kit.servo[channel].set_pulse_width_range(min_pulse, max_pulse)
        self.kit.servo[channel].actuation_range = actuation_range

    def release(self, channel: int) -> None:
        if not 0 <= channel <= 15:
            raise ValueError("channel must be in range 0..15")
        if self.backend == "servokit":
            self.kit.servo[channel].angle = None
            return
        self._set_pwm(channel, 0, 0)

    def close(self) -> None:
        if self.bus is not None:
            self.bus.close()
