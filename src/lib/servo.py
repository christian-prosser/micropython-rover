"""Angle-clamped RC servo wrapper and pan/tilt mount helper for Pyboard.

References:
- MicroPython `pyb.Servo` API (v1.29, STM32 / Pyboard):
  https://docs.micropython.org/en/v1.29.0/library/pyb.Servo.html

Key Details:
- Pyboard hardware servo headers `pyb.Servo(1..4)` map to pins `X1..X4` (50 Hz PWM).
- Default `pyb.Servo` pulse calibration is `(640, 2420, 1500, 2470, 2200)` us;
  use `BoundedServo.calibrate(...)` if your SG90/MG90S endpoints differ.
- Calling `release()` sets `pulse_width(0)` to stop pulses so idle servos do not
  buzz, heat up, or draw continuous holding current.
- `sweep_angles()` is a pure, non-blocking generator so both synchronous shakedown
  scripts and `asyncio` scanning loops can share the same angle-stepping logic.
"""

import pyb


class BoundedServo:
    """Wrapper around `pyb.Servo` that enforces mechanical angle limits.

    Prevents accidental commands from driving a servo past its physical stop.
    """

    def __init__(
        self,
        servo_id,
        min_angle=-60,
        max_angle=60,
        center_angle=0,
        invert=False,
    ):
        if min_angle > max_angle:
            raise ValueError("min_angle must be <= max_angle")
        self.servo_id = servo_id
        self.min_angle = min_angle
        self.max_angle = max_angle
        self.center_angle = self._clamp(center_angle)
        self.invert = bool(invert)
        self._servo = pyb.Servo(servo_id)
        # Unknown until first commanded so we never lie about physical horn position
        self._logical_angle = None

    def _clamp(self, deg):
        if deg < self.min_angle:
            return self.min_angle
        if deg > self.max_angle:
            return self.max_angle
        return deg

    def angle(self, deg=None, time_ms=0):
        """Get last commanded logical angle (`None` if uncommanded/released), or move to `deg`.

        `time_ms` uses Pyboard's hardware-interpolated servo transition duration.
        """
        if deg is None:
            return self._logical_angle

        clamped = self._clamp(deg)
        hw_angle = -clamped if self.invert else clamped
        if time_ms > 0:
            self._servo.angle(hw_angle, time_ms)
        else:
            self._servo.angle(hw_angle)
        self._logical_angle = clamped
        return clamped

    def center(self, time_ms=0):
        """Move servo to its configured center angle."""
        return self.angle(self.center_angle, time_ms=time_ms)

    def release(self):
        """Stop PWM pulses so the servo relaxes instead of buzzing/drawing holding current."""
        self._servo.pulse_width(0)
        self._logical_angle = None

    def calibrate(
        self,
        pulse_min,
        pulse_max,
        pulse_centre,
        pulse_angle_90=None,
        pulse_speed_100=None,
    ):
        """Pass pulse-width timing calibration (in microseconds) to `pyb.Servo.calibration`."""
        if pulse_angle_90 is not None and pulse_speed_100 is not None:
            self._servo.calibration(
                pulse_min, pulse_max, pulse_centre, pulse_angle_90, pulse_speed_100
            )
        else:
            self._servo.calibration(pulse_min, pulse_max, pulse_centre)

    def sweep_angles(self, start_deg, end_deg, step_deg=15):
        """Pure, non-blocking generator yielding clamped angles from `start_deg` to `end_deg`.

        Usable from both synchronous scripts (`time.sleep_ms`) and `asyncio` loops
        (`await asyncio.sleep_ms`) without coupling sleep mechanics into the driver.
        """
        if step_deg <= 0:
            raise ValueError("step_deg must be > 0")
        start = self._clamp(start_deg)
        end = self._clamp(end_deg)
        step = step_deg if end >= start else -step_deg

        current = start
        while True:
            yield current
            if current == end:
                break
            nxt = current + step
            if (step > 0 and nxt > end) or (step < 0 and nxt < end):
                current = end
            else:
                current = nxt


class PanTilt:
    """Two-axis pan/tilt mount composed of two `BoundedServo` instances."""

    def __init__(self, pan_servo, tilt_servo):
        self.pan = pan_servo
        self.tilt = tilt_servo

    def look(self, pan_deg, tilt_deg, time_ms=0):
        """Point the mount to `(pan_deg, tilt_deg)` within each axis's safe bounds."""
        p = self.pan.angle(pan_deg, time_ms=time_ms)
        t = self.tilt.angle(tilt_deg, time_ms=time_ms)
        return (p, t)

    def center(self, time_ms=0):
        """Return both axes to their center positions."""
        return (self.pan.center(time_ms=time_ms), self.tilt.center(time_ms=time_ms))

    def release(self):
        """Release PWM pulses on both servos."""
        self.pan.release()
        self.tilt.release()
