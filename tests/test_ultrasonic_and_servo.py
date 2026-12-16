"""Host-side unit tests for sd/lib/ultrasonic.py and sd/lib/servo.py."""

from __future__ import annotations

import importlib
import sys
import unittest
from pathlib import Path

from tests.fakes import install_fakes

ROOT = Path(__file__).resolve().parents[1]
SD_DIR = str(ROOT / "sd")
if SD_DIR not in sys.path:
    sys.path.insert(0, SD_DIR)


class TestUltrasonic(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        sys.modules.pop("lib.ultrasonic", None)
        self.us = importlib.import_module("lib.ultrasonic")
        self.sensor = self.us.Ultrasonic("Y3", "Y4", timeout_us=30_000, cooldown_ms=60)

    def test_single_ping_converts_microseconds_to_cm(self):
        # 582 us round-trip -> (582 / 2) / 29.1 = 10.0 cm
        self.ctx["pulse_responses"].append(582)
        dist = self.sensor.distance_in_cm()
        self.assertIsNotNone(dist)
        self.assertAlmostEqual(dist, 10.0, places=3)

    def test_timeout_returns_none(self):
        self.ctx["pulse_responses"].append(-1)
        self.assertIsNone(self.sensor.distance_in_cm())
        self.ctx["pulse_responses"].append(-2)
        self.assertIsNone(self.sensor.distance_in_inches())

    def test_cooldown_sleeps_between_back_to_back_pings(self):
        self.ctx["pulse_responses"].extend([582, 1164])
        self.sensor.distance_in_cm()
        self.assertEqual(self.ctx["clock"].sleeps_ms, [])

        self.sensor.distance_in_cm()
        self.assertEqual(self.ctx["clock"].sleeps_ms, [60])

    def test_median_filtering_rejects_outliers_and_timeouts(self):
        # 3 samples: outlier 500cm (29100us), valid 20cm (1164us), valid 21cm (1222us)
        self.ctx["pulse_responses"].extend([29100, 1164, 1222])
        dist = self.sensor.distance_in_cm(samples=3)
        self.assertIsNotNone(dist)
        self.assertAlmostEqual(dist, 1222 / 2 / 29.1, places=3)

        # Mix of timeouts and valid readings
        self.ctx["pulse_responses"].extend([-1, 582, -2])
        dist2 = self.sensor.distance_in_cm(samples=3)
        self.assertIsNotNone(dist2)
        self.assertAlmostEqual(dist2, 10.0, places=3)


class TestSafeServo(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        sys.modules.pop("lib.servo", None)
        self.sv = importlib.import_module("lib.servo")

    def test_clamps_to_safe_bounds(self):
        servo = self.sv.SafeServo(1, min_angle=-45, max_angle=45)
        self.assertEqual(servo.angle(90), 45)
        self.assertEqual(self.ctx["servos"][1].angle(), 45)
        self.assertEqual(servo.angle(-120), -45)
        self.assertEqual(self.ctx["servos"][1].angle(), -45)

    def test_invert_negates_hardware_angle_only(self):
        servo = self.sv.SafeServo(1, min_angle=-60, max_angle=60, invert=True)
        logical = servo.angle(30, time_ms=200)
        self.assertEqual(logical, 30)
        self.assertEqual(servo.angle(), 30)
        self.assertEqual(self.ctx["servos"][1].angle(), -30)
        self.assertEqual(self.ctx["servos"][1].history[-1], (-30, 200))

    def test_sweep_clamps_and_reaches_endpoint(self):
        servo = self.sv.SafeServo(2, min_angle=-30, max_angle=30)
        angles = list(servo.sweep(-40, 25, step_deg=20, settle_ms=10))
        self.assertEqual(angles, [-30, -10, 10, 25])
        self.assertEqual(self.ctx["clock"].sleeps_ms, [10, 10, 10, 10])

    def test_pantilt_look_and_center(self):
        pan = self.sv.SafeServo(1, min_angle=-50, max_angle=50, center_angle=5)
        tilt = self.sv.SafeServo(2, min_angle=-20, max_angle=30, center_angle=0)
        pt = self.sv.PanTilt(pan, tilt)
        self.assertEqual(pt.look(80, -40), (50, -20))
        self.assertEqual(pt.center(), (5, 0))


if __name__ == "__main__":
    unittest.main()
