"""Host-side unit tests for Ultrasonic and BoundedServo / PanTilt drivers."""

from __future__ import annotations

import asyncio
import importlib
import sys
import unittest
from pathlib import Path

from tests.fakes import install_fakes

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = str(ROOT / "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)


class TestUltrasonic(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        self.addCleanup(self.ctx["restore"])
        sys.modules.pop("lib.ultrasonic", None)
        self.us = importlib.import_module("lib.ultrasonic")
        self.sensor = self.us.Ultrasonic("Y3", "Y4", timeout_us=30_000, cooldown_ms=60)

    def test_single_ping_converts_microseconds_to_cm_and_m(self):
        # At 20C: c = 343.42 m/s -> 582.38 us round-trip ~= 10.0 cm
        self.ctx["pulse_responses"].append(582)
        dist = self.sensor.distance_cm()
        self.assertIsNotNone(dist)
        self.assertAlmostEqual(dist, 10.0, delta=0.05)

        self.ctx["pulse_responses"].append(5824)
        dist_m = self.sensor.distance_m()
        self.assertIsNotNone(dist_m)
        self.assertAlmostEqual(dist_m, 1.0, delta=0.01)

    def test_timeout_returns_none(self):
        self.ctx["pulse_responses"].append(-1)
        self.assertIsNone(self.sensor.distance_cm())
        self.ctx["pulse_responses"].append(-2)
        self.assertIsNone(self.sensor.distance_m())

    def test_cooldown_sleeps_between_back_to_back_pings(self):
        self.ctx["pulse_responses"].extend([582, 1164])
        self.sensor.distance_cm()
        self.assertEqual(self.ctx["clock"].sleeps_ms, [])

        self.sensor.distance_cm()
        self.assertEqual(self.ctx["clock"].sleeps_ms, [60])

    def test_median_filtering_sync_and_async(self):
        # 3 samples: outlier 500cm, valid ~20cm, valid ~21cm
        self.ctx["pulse_responses"].extend([29100, 1164, 1222])
        dist = self.sensor.distance_cm(samples=3)
        self.assertIsNotNone(dist)
        self.assertAlmostEqual(dist, 21.0, delta=0.1)

        # Async median with timeouts mixed in
        self.ctx["pulse_responses"].extend([-1, 582, -2])
        dist_a = asyncio.run(self.sensor.distance_cm_async(samples=3))
        self.assertIsNotNone(dist_a)
        self.assertAlmostEqual(dist_a, 10.0, delta=0.05)


class TestBoundedServo(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        self.addCleanup(self.ctx["restore"])
        sys.modules.pop("lib.servo", None)
        self.sv = importlib.import_module("lib.servo")

    def test_initial_angle_is_none_until_commanded_and_after_release(self):
        servo = self.sv.BoundedServo(1, min_angle=-45, max_angle=45)
        self.assertIsNone(servo.angle())
        self.assertEqual(servo.angle(90), 45)
        self.assertEqual(self.ctx["servos"][1].angle(), 45)
        self.assertEqual(servo.angle(-120), -45)
        self.assertEqual(self.ctx["servos"][1].angle(), -45)

        servo.release()
        self.assertIsNone(servo.angle())
        self.assertEqual(self.ctx["servos"][1].pulse_width(), 0)

    def test_invert_and_calibrate(self):
        servo = self.sv.BoundedServo(1, min_angle=-60, max_angle=60, invert=True)
        logical = servo.angle(30, time_ms=200)
        self.assertEqual(logical, 30)
        self.assertEqual(servo.angle(), 30)
        self.assertEqual(self.ctx["servos"][1].angle(), -30)
        self.assertEqual(self.ctx["servos"][1].history[-1], (-30, 200))

        servo.calibrate(600, 2400, 1500)
        self.assertEqual(self.ctx["servos"][1].calibration()[:3], (600, 2400, 1500))

    def test_sweep_angles_is_pure_clamped_and_reaches_endpoint(self):
        servo = self.sv.BoundedServo(2, min_angle=-30, max_angle=30)
        angles = list(servo.sweep_angles(-40, 25, step_deg=20))
        self.assertEqual(angles, [-30, -10, 10, 25])
        # Pure generator performs zero sleeps
        self.assertEqual(self.ctx["clock"].sleeps_ms, [])

    def test_pantilt_look_center_and_release(self):
        pan = self.sv.BoundedServo(1, min_angle=-50, max_angle=50, center_angle=5)
        tilt = self.sv.BoundedServo(2, min_angle=-20, max_angle=30, center_angle=0)
        pt = self.sv.PanTilt(pan, tilt)
        self.assertEqual(pt.look(80, -40), (50, -20))
        self.assertEqual(pt.center(), (5, 0))
        pt.release()
        self.assertIsNone(pan.angle())
        self.assertIsNone(tilt.angle())


if __name__ == "__main__":
    unittest.main()
