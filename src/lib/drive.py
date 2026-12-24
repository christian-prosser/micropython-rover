"""Hardware-agnostic differential-drive chassis kinematics controller.

Accepts any two motor channels implementing `set_speed(float)`, `coast()`,
`brake()`, and `.speed` (e.g., `TB6612FNG.motor_a` / `motor_b`), keeping
higher-level driving logic decoupled from the underlying H-bridge driver.

Conventions:
- Commands (`left`, `right`, `throttle`, `turn`) are normalized to [-1.0, +1.0].
- Positive `throttle` drives forward; positive `turn` turns clockwise (right):
  `left = throttle + turn`, `right = throttle - turn`, proportionally scaled
  whenever `max(|left|, |right|) > 1.0` so turn curvature is preserved.
- Non-zero wheel magnitudes are optionally lifted into `[min_duty, 1.0]` to
  overcome static friction / DC motor stall deadband while keeping `0.0` at 0.
"""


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
