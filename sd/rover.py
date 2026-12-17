"""Top-level rover orchestration and safe startup shakedown.

Importing this module does NOT touch hardware peripherals; call `Rover()` or
`main()` explicitly so REPL debugging and `shakedown` remain clean.
"""

import time

import micropython
import pyb

import config
from lib.motor_driver import TB6612FNG, DifferentialDrive


class Rover:
    """High-level rover controller owning the chassis and onboard indicators."""

    def __init__(self):
        self.leds = [pyb.LED(i) for i in range(1, 5)]
        self.motors = TB6612FNG(
            stby=config.MOTOR_STBY,
            a=config.MOTOR_A_PINS,
            b=config.MOTOR_B_PINS,
            pwm_freq=config.MOTOR_PWM_FREQ,
            invert_a=config.MOTOR_A_INVERT,
            invert_b=config.MOTOR_B_INVERT,
        )
        left, right = (
            (self.motors.motor_b, self.motors.motor_a)
            if config.MOTOR_SWAP_SIDES
            else (self.motors.motor_a, self.motors.motor_b)
        )
        self.drive = DifferentialDrive(
            left=left,
            right=right,
            min_duty=config.MOTOR_MIN_DUTY,
            left_trim=config.MOTOR_LEFT_TRIM,
            right_trim=config.MOTOR_RIGHT_TRIM,
            standby_fn=self.motors.standby,
        )
        self._demo_running = False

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
