"""Safe angle-clamped servo wrapper and pan/tilt helper for Pyboard servo headers."""

import time

import pyb


class SafeServo:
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
        self._logical_angle = self.center_angle

    def _clamp(self, deg):
        if deg < self.min_angle:
            return self.min_angle
        if deg > self.max_angle:
            return self.max_angle
        return deg

    def angle(self, deg=None, time_ms=0):
        """Get current logical angle, or move to `deg` (clamped to safe limits).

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

    def sweep(self, start_deg, end_deg, step_deg=15, settle_ms=150):
        """Step through clamped angles from `start_deg` to `end_deg`, yielding each angle."""
        if step_deg <= 0:
            raise ValueError("step_deg must be > 0")
        start = self._clamp(start_deg)
        end = self._clamp(end_deg)
        step = step_deg if end >= start else -step_deg

        current = start
        while True:
            applied = self.angle(current)
            if settle_ms > 0:
                time.sleep_ms(settle_ms)
            yield applied
            if current == end:
                break
            nxt = current + step
            if (step > 0 and nxt > end) or (step < 0 and nxt < end):
                current = end
            else:
                current = nxt


class PanTilt:
    """Two-axis pan/tilt mount composed of two `SafeServo` instances."""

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
