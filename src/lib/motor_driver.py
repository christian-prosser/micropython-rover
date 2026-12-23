"""TB6612FNG dual H-bridge motor driver and decoupled differential-drive controller.

SparkFun Dual Motor Driver - TB6612FNG (1A):
https://www.sparkfun.com/products/9457

TB6612FNG Truth Table:
| IN1 | IN2 | PWM | STBY | OUT1 | OUT2 | Mode                 |
|-----|-----|-----|------|------|------|----------------------|
| H   | H   | H/L | H    | L    | L    | Short brake          |
| L   | H   | H   | H    | L    | H    | CCW (negative speed) |
| L   | H   | L   | H    | L    | L    | Short brake          |
| H   | L   | H   | H    | H    | L    | CW  (positive speed) |
| H   | L   | L   | H    | L    | L    | Short brake          |
| L   | L   | H/L | H    | OFF  | OFF  | Stop (High-Z coast)  |
| H/L | H/L | H/L | L    | OFF  | OFF  | Standby (High-Z)     |

All speeds are normalized to [-1.0, +1.0] and all low-level methods are
non-blocking so they compose cleanly with `asyncio` control loops.
"""

import machine
from micropython import const

_MAX_U16 = const(65535)


def _as_out_pin(pin):
    if isinstance(pin, machine.Pin):
        pin.init(machine.Pin.OUT, value=0)
        return pin
    return machine.Pin(pin, machine.Pin.OUT, value=0)


def _clamp(value, low, high):
    if value < low:
        return low
    if value > high:
        return high
    return value


def _unit_to_u16(magnitude):
    if magnitude <= 0.0:
        return 0
    if magnitude >= 1.0:
        return _MAX_U16
    return int(magnitude * _MAX_U16)


class MotorChannel:
    """Single H-bridge motor channel with glitch-free normalized speed control."""

    def __init__(self, in1, in2, pwm, pwm_freq=20_000, invert=False, wake_fn=None):
        self._in1 = _as_out_pin(in1)
        self._in2 = _as_out_pin(in2)
        self._pwm = machine.PWM(machine.Pin(pwm), freq=pwm_freq, duty_u16=0)
        self._invert = bool(invert)
        self._wake_fn = wake_fn
        self._logical_speed = 0.0
        self._applied_speed = 0.0

    @property
    def speed(self):
        """Current logical speed in [-1.0, +1.0]."""
        return self._logical_speed

    def set_speed(self, speed):
        """Drive channel at normalized speed in [-1.0, +1.0].

        `0.0` coasts the motor to a stop. Positive speed drives forward (CW
        unless `invert=True`); negative drives reverse (CCW unless `invert=True`).
        """
        clamped = float(_clamp(speed, -1.0, 1.0))
        if clamped == 0.0:
            self.coast()
            return

        if self._wake_fn is not None:
            self._wake_fn()

        applied = -clamped if self._invert else clamped
        changing_dir = (self._applied_speed == 0.0) or (
            (applied > 0.0) != (self._applied_speed > 0.0)
        )
        if changing_dir:
            # Drop PWM to 0 before flipping direction pins to prevent power/shoot-through glitches.
            self._pwm.duty_u16(0)

        if applied > 0.0:
            # CW: IN1=H, IN2=L
            self._in2.value(0)
            self._in1.value(1)
        else:
            # CCW: IN1=L, IN2=H
            self._in1.value(0)
            self._in2.value(1)

        self._pwm.duty_u16(_unit_to_u16(abs(applied)))
        self._logical_speed = clamped
        self._applied_speed = applied

    def coast(self):
        """Stop motor in high-impedance coast mode (non-blocking, 0% PWM)."""
        self._pwm.duty_u16(0)
        self._in1.value(0)
        self._in2.value(0)
        self._logical_speed = 0.0
        self._applied_speed = 0.0

    def brake(self):
        """Engage active short brake (non-blocking)."""
        if self._wake_fn is not None:
            self._wake_fn()
        self._pwm.duty_u16(0)
        self._in1.value(1)
        self._in2.value(1)
        self._logical_speed = 0.0
        self._applied_speed = 0.0

    def deinit(self):
        """Coast the motor and release the PWM peripheral."""
        self.coast()
        self._pwm.deinit()


class TB6612FNG:
    """Dual H-bridge chip driver owning shared `STBY` plus `motor_a` and `motor_b`.

    Supports use as a context manager (`with TB6612FNG(...) as driver:`) so
    motors always enter standby on normal exit or unhandled exceptions.
    """

    def __init__(
        self,
        stby,
        a,
        b,
        pwm_freq=20_000,
        invert_a=False,
        invert_b=False,
    ):
        self._stby = _as_out_pin(stby)
        ain1, ain2, pwma = a
        bin1, bin2, pwmb = b

        self.motor_a = MotorChannel(
            ain1,
            ain2,
            pwma,
            pwm_freq=pwm_freq,
            invert=invert_a,
            wake_fn=self.wake,
        )
        self.motor_b = MotorChannel(
            bin1,
            bin2,
            pwmb,
            pwm_freq=pwm_freq,
            invert=invert_b,
            wake_fn=self.wake,
        )

    @property
    def is_standby(self):
        """True when the chip is in low-power standby (STBY low)."""
        return self._stby.value() == 0

    def wake(self):
        """Disable standby so the H-bridges can drive the motors."""
        if self._stby.value() == 0:
            self._stby.value(1)

    def standby(self):
        """Coast both motors and enter low-power standby (STBY low)."""
        self.motor_a.coast()
        self.motor_b.coast()
        self._stby.value(0)

    def coast(self):
        """Coast both channels (non-blocking)."""
        self.motor_a.coast()
        self.motor_b.coast()

    def brake(self):
        """Active short-brake both channels (non-blocking)."""
        self.motor_a.brake()
        self.motor_b.brake()

    def deinit(self):
        """Put chip into standby and release PWM peripherals."""
        self.standby()
        self.motor_a.deinit()
        self.motor_b.deinit()

    def __enter__(self):
        return self

    def __exit__(self, _exc_type, _exc_val, _exc_tb):
        self.standby()
        return False


class DifferentialDrive:
    """Chassis-level differential drive over any two `MotorChannel`-like motors.

    All commands are normalized to [-1.0, +1.0]. Handles optional deadband
    compensation (`min_duty`), per-side straight-line trim, and arcade mixing.
    """

    def __init__(
        self,
        left,
        right,
        min_duty=0.0,
        left_trim=1.0,
        right_trim=1.0,
        standby_fn=None,
    ):
        if not (0.0 <= min_duty < 1.0):
            raise ValueError("min_duty must be in [0.0, 1.0)")
        if left_trim <= 0.0 or right_trim <= 0.0:
            raise ValueError("trim values must be > 0")
        self.left = left
        self.right = right
        self.min_duty = float(min_duty)
        self.left_trim = float(left_trim)
        self.right_trim = float(right_trim)
        self._standby_fn = standby_fn

    @property
    def speeds(self):
        """Current `(left_speed, right_speed)` applied to the channels."""
        return (self.left.speed, self.right.speed)

    def _scale(self, command, trim):
        if command == 0.0:
            return 0.0
        sign = 1.0 if command > 0.0 else -1.0
        mag = min(abs(command), 1.0) * trim
        if mag <= 0.0:
            return 0.0
        if self.min_duty > 0.0:
            mag = self.min_duty + mag * (1.0 - self.min_duty)
        if mag > 1.0:
            mag = 1.0
        return sign * mag

    def drive(self, left, right):
        """Set left and right wheel commands independently in [-1.0, +1.0]."""
        self.left.set_speed(self._scale(left, self.left_trim))
        self.right.set_speed(self._scale(right, self.right_trim))

    def arcade(self, throttle, turn):
        """Mix `throttle` and `turn` in [-1.0, +1.0] (`+turn` turns right)."""
        left = throttle + turn
        right = throttle - turn
        peak = max(abs(left), abs(right))
        if peak > 1.0:
            left /= peak
            right /= peak
        self.drive(left, right)

    def coast(self):
        """Coast both wheels (non-blocking)."""
        self.left.coast()
        self.right.coast()

    def brake(self):
        """Active short-brake both wheels (non-blocking)."""
        self.left.brake()
        self.right.brake()

    def standby(self):
        """Put underlying motor driver in standby (or coast if no standby hook)."""
        if self._standby_fn is not None:
            self._standby_fn()
        else:
            self.coast()

    def __enter__(self):
        return self

    def __exit__(self, _exc_type, _exc_val, _exc_tb):
        self.standby()
        return False
