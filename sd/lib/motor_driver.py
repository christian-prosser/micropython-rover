"""TB6612FNG dual H-bridge motor driver and differential-drive helper.

SparkFun Dual Motor Driver - TB6612FNG (1A):
https://www.sparkfun.com/products/9457

TB6612FNG Truth Table:
| IN1 | IN2 | PWM | STBY | OUT1 | OUT2 | Mode                 |
|-----|-----|-----|------|------|------|----------------------|
| H   | H   | H/L | H    | L    | L    | Short brake          |
| L   | H   | H   | H    | L    | H    | CCW                  |
| L   | H   | L   | H    | L    | L    | Short brake          |
| H   | L   | H   | H    | H    | L    | CW                   |
| H   | L   | L   | H    | L    | L    | Short brake          |
| L   | L   | H/L | H    | OFF  | OFF  | Stop (High-Z coast)  |
| H/L | H/L | H/L | L    | OFF  | OFF  | Standby (High-Z)     |
"""

import time

import machine
from micropython import const

MOTOR_A = const(0)
MOTOR_B = const(1)
MOTOR_AB = const(2)

DIR_CCW = const(0)
DIR_CW = const(1)

MAX_SPEED = const(100)
_MAX_U16 = const(65535)


def _as_out_pin(pin):
    if isinstance(pin, machine.Pin):
        pin.init(machine.Pin.OUT, value=0)
        return pin
    return machine.Pin(pin, machine.Pin.OUT, value=0)


def _percent_to_u16(percent):
    if percent <= 0:
        return 0
    if percent >= MAX_SPEED:
        return _MAX_U16
    return int(percent * _MAX_U16 / MAX_SPEED)


class DualMotorDriver:
    """Low-level electrical driver for a TB6612FNG dual motor controller."""

    def __init__(
        self,
        stby_pin="X17",
        ain1_pin="Y6",
        ain2_pin="Y5",
        pwma_pin="Y7",
        bin1_pin="X11",
        bin2_pin="X12",
        pwmb_pin="Y8",
        pwm_freq=20_000,
        invert_a=False,
        invert_b=False,
    ):
        self._stby = _as_out_pin(stby_pin)

        # Motor A
        self._ain1 = _as_out_pin(ain1_pin)
        self._ain2 = _as_out_pin(ain2_pin)
        self._pwma = machine.PWM(machine.Pin(pwma_pin), freq=pwm_freq, duty_u16=0)

        # Motor B
        self._bin1 = _as_out_pin(bin1_pin)
        self._bin2 = _as_out_pin(bin2_pin)
        self._pwmb = machine.PWM(machine.Pin(pwmb_pin), freq=pwm_freq, duty_u16=0)

        self._invert_a = bool(invert_a)
        self._invert_b = bool(invert_b)

        # Track signed speeds (-100..+100) for direction-change glitch prevention
        self._speed_a = 0.0
        self._speed_b = 0.0

    def wake(self):
        """Disable standby mode so the H-bridges can drive the motors."""
        self._stby.value(1)

    # Alias preserved for backwards compatibility
    start_up = wake

    def standby(self):
        """Enter low-power standby (high-impedance outputs, 0% PWM)."""
        self._pwma.duty_u16(0)
        self._pwmb.duty_u16(0)
        self._ain1.value(0)
        self._ain2.value(0)
        self._bin1.value(0)
        self._bin2.value(0)
        self._stby.value(0)
        self._speed_a = 0.0
        self._speed_b = 0.0

    def coast(self, motor=MOTOR_AB):
        """Stop motor(s) in high-impedance coast mode (non-blocking, 0% PWM)."""
        self._validate_motor(motor)
        if motor in (MOTOR_A, MOTOR_AB):
            self._pwma.duty_u16(0)
            self._ain1.value(0)
            self._ain2.value(0)
            self._speed_a = 0.0
        if motor in (MOTOR_B, MOTOR_AB):
            self._pwmb.duty_u16(0)
            self._bin1.value(0)
            self._bin2.value(0)
            self._speed_b = 0.0

    def short_brake(self, motor=MOTOR_AB):
        """Engage active short brake on motor(s) (non-blocking)."""
        self._validate_motor(motor)
        self.wake()
        if motor in (MOTOR_A, MOTOR_AB):
            self._pwma.duty_u16(0)
            self._ain1.value(1)
            self._ain2.value(1)
            self._speed_a = 0.0
        if motor in (MOTOR_B, MOTOR_AB):
            self._pwmb.duty_u16(0)
            self._bin1.value(1)
            self._bin2.value(1)
            self._speed_b = 0.0

    brake = short_brake

    def stop(self, motor=MOTOR_AB, brake_for_ms=0):
        """Stop motor(s). If brake_for_ms > 0, actively short-brake first then coast."""
        self._validate_motor(motor)
        if brake_for_ms > 0:
            self.short_brake(motor)
            time.sleep_ms(brake_for_ms)
        self.coast(motor)

    def set_speed(self, motor, speed):
        """Set motor speed in [-100, +100].

        Positive speed drives CW (forward), negative drives CCW (reverse),
        and 0 coasts the motor to a stop. Per-channel invert flags are applied.
        """
        self._validate_motor(motor)

        if speed > MAX_SPEED:
            speed = MAX_SPEED
        elif speed < -MAX_SPEED:
            speed = -MAX_SPEED

        if speed == 0:
            self.coast(motor)
            return

        self.wake()
        if motor in (MOTOR_A, MOTOR_AB):
            applied_a = float(-speed if self._invert_a else speed)
            self._apply_channel(
                self._ain1,
                self._ain2,
                self._pwma,
                applied_a,
                self._speed_a,
            )
            self._speed_a = applied_a
        if motor in (MOTOR_B, MOTOR_AB):
            applied_b = float(-speed if self._invert_b else speed)
            self._apply_channel(
                self._bin1,
                self._bin2,
                self._pwmb,
                applied_b,
                self._speed_b,
            )
            self._speed_b = applied_b

    def move(self, motor, speed, direction=DIR_CW):
        """Drive motor at speed [0..100] and direction (DIR_CW or DIR_CCW).

        Negative speed reverses the requested direction.
        """
        if direction not in (DIR_CW, DIR_CCW):
            raise ValueError("direction must be DIR_CW or DIR_CCW")
        signed = speed if direction == DIR_CW else -speed
        self.set_speed(motor, signed)

    def deinit(self):
        """Put driver in standby and release PWM peripherals."""
        self.standby()
        self._pwma.deinit()
        self._pwmb.deinit()

    @staticmethod
    def _validate_motor(motor):
        if motor not in (MOTOR_A, MOTOR_B, MOTOR_AB):
            raise ValueError("motor must be MOTOR_A, MOTOR_B, or MOTOR_AB")

    @staticmethod
    def _apply_channel(in1, in2, pwm, signed_speed, prev_speed):
        # Always drop PWM to 0 before updating direction pins whenever reversing
        # or starting from rest so the H-bridge never sees a transient glitch.
        changing_dir = (prev_speed == 0) or ((signed_speed > 0) != (prev_speed > 0))
        if changing_dir:
            pwm.duty_u16(0)

        if signed_speed > 0:
            # CW: IN1=H, IN2=L
            in2.value(0)
            in1.value(1)
        else:
            # CCW: IN1=L, IN2=H
            in1.value(0)
            in2.value(1)

        pwm.duty_u16(_percent_to_u16(abs(signed_speed)))


class DifferentialDrive:
    """High-level differential-drive controller over a DualMotorDriver.

    Handles left/right wheel mapping, optional deadband compensation, trim,
    and arcade (throttle + turn) mixing.
    """

    def __init__(
        self,
        driver,
        left_motor=MOTOR_A,
        right_motor=MOTOR_B,
        min_duty=0,
        left_trim=1.0,
        right_trim=1.0,
    ):
        self.driver = driver
        self.left_motor = left_motor
        self.right_motor = right_motor
        self.min_duty = min_duty
        self.left_trim = left_trim
        self.right_trim = right_trim

    def _scale(self, command, trim):
        if command == 0:
            return 0.0
        sign = 1.0 if command > 0 else -1.0
        mag = min(abs(command), MAX_SPEED) * trim
        if mag <= 0:
            return 0.0
        if self.min_duty > 0:
            mag = self.min_duty + (mag / MAX_SPEED) * (MAX_SPEED - self.min_duty)
        if mag > MAX_SPEED:
            mag = MAX_SPEED
        return sign * mag

    def drive(self, left, right):
        """Set left and right wheel speeds independently in [-100, +100]."""
        self.driver.set_speed(self.left_motor, self._scale(left, self.left_trim))
        self.driver.set_speed(self.right_motor, self._scale(right, self.right_trim))

    def arcade(self, throttle, turn):
        """Mix throttle [-100..+100] and turn [-100..+100] (+turn turns right)."""
        left = throttle + turn
        right = throttle - turn
        peak = max(abs(left), abs(right))
        if peak > MAX_SPEED:
            scale = MAX_SPEED / peak
            left *= scale
            right *= scale
        self.drive(left, right)

    def coast(self):
        self.driver.coast(MOTOR_AB)

    def brake(self):
        self.driver.short_brake(MOTOR_AB)

    def stop(self, brake_for_ms=0):
        self.driver.stop(MOTOR_AB, brake_for_ms=brake_for_ms)

    def standby(self):
        self.driver.standby()
