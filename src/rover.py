"""Top-level rover hardware container and startup orchestration.

Importing this module or constructing `Rover()` does NOT initialize hardware
peripherals — each subsystem is lazily initialized on first property access so
REPL debugging, `shakedown`, and partial bench setups work cleanly.
"""

import time

import machine
import micropython
import pyb

import config
from lib.bmp180 import BMP180
from lib.drive import DifferentialDrive
from lib.mpu9150 import MPU9150
from lib.serial_link import SerialLink
from lib.servo import BoundedServo, PanTilt
from lib.tb6612fng import TB6612FNG
from lib.ultrasonic import Ultrasonic


class Rover:
    """Lazy hardware container and high-level controller for the rover."""

    def __init__(self):
        self._leds = None
        self._motors = None
        self._drive = None
        self._i2c_baro = None
        self._i2c_imu = None
        self._sonar = None
        self._baro = None
        self._imu = None
        self._mount = None
        self._bt = None
        self._demo_running = False

    @property
    def leds(self):
        if self._leds is None:
            self._leds = [pyb.LED(i) for i in range(1, 5)]
        return self._leds

    @property
    def motors(self):
        if self._motors is None:
            self._motors = TB6612FNG(
                stby=config.MOTOR_STBY,
                a=config.MOTOR_A_PINS,
                b=config.MOTOR_B_PINS,
                pwm_freq=config.MOTOR_PWM_FREQ,
                invert_a=config.MOTOR_A_INVERT,
                invert_b=config.MOTOR_B_INVERT,
            )
        return self._motors

    @property
    def drive(self):
        if self._drive is None:
            left, right = (
                (self.motors.motor_b, self.motors.motor_a)
                if config.MOTOR_SWAP_SIDES
                else (self.motors.motor_a, self.motors.motor_b)
            )
            self._drive = DifferentialDrive(
                left=left,
                right=right,
                min_duty=config.MOTOR_MIN_DUTY,
                left_trim=config.MOTOR_LEFT_TRIM,
                right_trim=config.MOTOR_RIGHT_TRIM,
                standby_fn=self.motors.standby,
            )
        return self._drive

    @property
    def i2c_baro(self):
        if self._i2c_baro is None:
            self._i2c_baro = machine.I2C(config.I2C_BMP180_BUS, freq=config.I2C_FREQ)
        return self._i2c_baro

    @property
    def i2c_imu(self):
        if self._i2c_imu is None:
            self._i2c_imu = machine.I2C(config.I2C_IMU_BUS, freq=config.I2C_FREQ)
        return self._i2c_imu

    @property
    def sonar(self):
        if self._sonar is None:
            self._sonar = Ultrasonic(
                config.ULTRASONIC_TRIG,
                config.ULTRASONIC_ECHO,
                timeout_us=config.ULTRASONIC_TIMEOUT_US,
                cooldown_ms=config.ULTRASONIC_COOLDOWN_MS,
            )
        return self._sonar

    @property
    def baro(self):
        if self._baro is None:
            self._baro = BMP180(self.i2c_baro)
        return self._baro

    @property
    def imu(self):
        if self._imu is None:
            self._imu = MPU9150(self.i2c_imu)
        return self._imu

    @property
    def mount(self):
        if self._mount is None:
            pan = BoundedServo(
                config.SERVO_PAN_ID,
                min_angle=config.SERVO_PAN_MIN,
                max_angle=config.SERVO_PAN_MAX,
                center_angle=config.SERVO_PAN_CENTER,
            )
            tilt = BoundedServo(
                config.SERVO_TILT_ID,
                min_angle=config.SERVO_TILT_MIN,
                max_angle=config.SERVO_TILT_MAX,
                center_angle=config.SERVO_TILT_CENTER,
            )
            self._mount = PanTilt(pan, tilt)
        return self._mount

    @property
    def bt(self):
        if self._bt is None:
            uart = machine.UART(config.BT_UART_ID, config.BT_BAUDRATE)
            self._bt = SerialLink(uart)
        return self._bt

    def safe_shutdown(self):
        """Safely park any already-initialized actuators without touching others."""
        if self._motors is not None:
            self._motors.standby()
        if self._mount is not None:
            self._mount.release()
        if self._leds is not None:
            self.all_leds_off()

    def __enter__(self):
        return self

    def __exit__(self, _exc_type, _exc_val, _exc_tb):
        self.safe_shutdown()
        return False

    def all_leds_off(self):
        for led in self.leds:
            led.off()

    def demo_leds(self):
        try:
            for _ in range(3):
                for led in self.leds:
                    led.on()
                    time.sleep_ms(50)
                    led.off()
                for led in reversed(self.leds):
                    led.on()
                    time.sleep_ms(50)
                    led.off()
        finally:
            self.all_leds_off()

    def demo_motor(self):
        with self.drive:
            self.drive.arcade(0.0, 0.6)
            time.sleep_ms(500)
            self.drive.arcade(0.0, -0.6)
            time.sleep_ms(500)
            self.drive.arcade(0.6, 0.0)
            time.sleep_ms(1000)
            self.drive.arcade(0.6, 0.25)
            time.sleep_ms(1000)
            self.drive.arcade(0.6, -0.25)
            time.sleep_ms(1000)
            self.drive.brake()
            time.sleep_ms(50)

    def demo(self):
        if self._demo_running:
            return
        self._demo_running = True
        try:
            self.demo_leds()
            self.demo_motor()
        finally:
            self._demo_running = False

    def _run_demo_scheduled(self, _arg):
        self.demo()

    def _on_usr_switch(self):
        # Switch callbacks execute in hard-IRQ context; defer work via micropython.schedule
        # so demo() can safely allocate and sleep outside the interrupt handler.
        if not self._demo_running:
            try:
                micropython.schedule(self._run_demo_scheduled, 0)
            except RuntimeError:
                pass

    def bind_usr_switch(self):
        usr_switch = pyb.Switch()
        usr_switch.callback(self._on_usr_switch)


def main():
    print("rover main")
    rover = Rover()
    rover.demo_leds()
    rover.bind_usr_switch()
    return rover
