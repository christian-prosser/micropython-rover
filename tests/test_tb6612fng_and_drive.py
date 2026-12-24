"""Host-side unit tests for src/lib/tb6612fng.py and src/lib/drive.py."""

from __future__ import annotations

import importlib
import sys
import unittest
from pathlib import Path

from tests.fakes import install_fakes

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = str(ROOT / "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)


class TestTB6612FNG(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        self.addCleanup(self.ctx["restore"])
        sys.modules.pop("lib.tb6612fng", None)
        self.md = importlib.import_module("lib.tb6612fng")
        self.driver = self.md.TB6612FNG(
            stby="X17",
            a=("Y6", "Y5", "Y7"),
            b=("X11", "X12", "Y8"),
        )
        self.ctx["event_log"].clear()

    def test_init_starts_in_standby_zero_duty(self):
        self.assertTrue(self.driver.is_standby)
        self.assertEqual(self.driver.motor_a.speed, 0.0)
        self.assertEqual(self.driver.motor_b.speed, 0.0)
        self.assertEqual(self.driver.motor_a._pwm.duty_u16(), 0)
        self.assertEqual(self.driver.motor_b._pwm.duty_u16(), 0)
        self.assertEqual(self.driver.motor_a._pwm.freq(), 20_000)

    def test_positive_and_negative_speed_match_tb6612fng_truth_table(self):
        # Positive -> CW: IN1=H, IN2=L
        self.driver.motor_a.set_speed(0.5)
        self.assertFalse(self.driver.is_standby)
        self.assertEqual(self.driver.motor_a._in1.value(), 1)
        self.assertEqual(self.driver.motor_a._in2.value(), 0)
        self.assertAlmostEqual(self.driver.motor_a._pwm.duty_u16(), 65535 // 2, delta=1)
        self.assertAlmostEqual(self.driver.motor_a.speed, 0.5)

        # Negative -> CCW: IN1=L, IN2=H
        self.driver.motor_a.set_speed(-1.0)
        self.assertEqual(self.driver.motor_a._in1.value(), 0)
        self.assertEqual(self.driver.motor_a._in2.value(), 1)
        self.assertEqual(self.driver.motor_a._pwm.duty_u16(), 65535)
        self.assertAlmostEqual(self.driver.motor_a.speed, -1.0)

    def test_speed_is_clamped_to_unit_range(self):
        self.driver.motor_b.set_speed(2.5)
        self.assertEqual(self.driver.motor_b.speed, 1.0)
        self.assertEqual(self.driver.motor_b._pwm.duty_u16(), 65535)

        self.driver.motor_b.set_speed(-3.0)
        self.assertEqual(self.driver.motor_b.speed, -1.0)
        self.assertEqual(self.driver.motor_b._pwm.duty_u16(), 65535)

    def test_direction_reversal_drops_pwm_before_toggling_pins(self):
        self.driver.motor_a.set_speed(0.8)
        self.ctx["event_log"].clear()

        self.driver.motor_a.set_speed(-0.6)
        log = self.ctx["event_log"]
        pwm_zero_idx = log.index(("pwm", "Y7", 0))
        pin_change_indices = [
            i for i, e in enumerate(log) if e[0] == "pin" and e[1] in ("Y6", "Y5")
        ]
        self.assertTrue(pin_change_indices)
        self.assertLess(pwm_zero_idx, min(pin_change_indices))

    def test_coast_and_brake_are_non_blocking_with_zero_duty(self):
        self.driver.motor_a.set_speed(0.9)
        self.driver.motor_a.brake()
        self.assertEqual(self.ctx["clock"].sleeps_ms, [])
        self.assertEqual(self.driver.motor_a._in1.value(), 1)
        self.assertEqual(self.driver.motor_a._in2.value(), 1)
        self.assertEqual(self.driver.motor_a._pwm.duty_u16(), 0)
        self.assertEqual(self.driver.motor_a.speed, 0.0)

        self.driver.motor_a.coast()
        self.assertEqual(self.driver.motor_a._in1.value(), 0)
        self.assertEqual(self.driver.motor_a._in2.value(), 0)
        self.assertEqual(self.driver.motor_a._pwm.duty_u16(), 0)

    def test_invert_channel_preserves_logical_speed_without_spurious_zero(self):
        inv = self.md.TB6612FNG(
            stby="X17",
            a=("Y6", "Y5", "Y7"),
            b=("X11", "X12", "Y8"),
            invert_a=True,
        )
        inv.motor_a.set_speed(0.4)
        self.assertEqual(inv.motor_a.speed, 0.4)
        # Inverted +0.4 -> electrical CCW (IN1=0, IN2=1)
        self.assertEqual(inv.motor_a._in1.value(), 0)
        self.assertEqual(inv.motor_a._in2.value(), 1)

        self.ctx["event_log"].clear()
        inv.motor_a.set_speed(0.7)
        self.assertEqual(inv.motor_a.speed, 0.7)
        self.assertNotIn(("pwm", "Y7", 0), self.ctx["event_log"])

    def test_context_manager_enters_standby_on_exception(self):
        with self.assertRaises(RuntimeError):
            with self.driver:
                self.driver.motor_a.set_speed(0.5)
                self.assertFalse(self.driver.is_standby)
                raise RuntimeError("boom")
        self.assertTrue(self.driver.is_standby)
        self.assertEqual(self.driver.motor_a.speed, 0.0)
        self.assertEqual(self.driver.motor_a._pwm.duty_u16(), 0)


class TestDifferentialDrive(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        self.addCleanup(self.ctx["restore"])
        sys.modules.pop("lib.tb6612fng", None)
        sys.modules.pop("lib.drive", None)
        self.md = importlib.import_module("lib.tb6612fng")
        self.drv = importlib.import_module("lib.drive")
        self.driver = self.md.TB6612FNG(
            stby="X17",
            a=("Y6", "Y5", "Y7"),
            b=("X11", "X12", "Y8"),
        )
        self.chassis = self.drv.DifferentialDrive(
            left=self.driver.motor_a,
            right=self.driver.motor_b,
            min_duty=0.3,
            standby_fn=self.driver.standby,
        )

    def test_arcade_normalizes_when_exceeding_unit_magnitude(self):
        # throttle=1.0, turn=0.5 -> raw (1.5, 0.5) -> normalized (1.0, 1/3)
        self.chassis.arcade(1.0, 0.5)
        self.assertEqual(self.driver.motor_a._pwm.duty_u16(), 65535)
        # Right motor at 1/3 -> deadband scaled: 0.3 + (1/3)*0.7 = 0.5333...
        expected_right = int((0.3 + (1.0 / 3.0) * 0.7) * 65535)
        self.assertAlmostEqual(self.driver.motor_b._pwm.duty_u16(), expected_right, delta=5)
        left_s, right_s = self.chassis.speeds
        self.assertAlmostEqual(left_s, 1.0)
        self.assertAlmostEqual(right_s, 0.3 + (1.0 / 3.0) * 0.7, places=4)

    def test_zero_command_stays_stopped_despite_min_duty(self):
        self.chassis.drive(0.0, 0.0)
        self.assertEqual(self.chassis.speeds, (0.0, 0.0))
        self.assertEqual(self.driver.motor_a._pwm.duty_u16(), 0)
        self.assertEqual(self.driver.motor_b._pwm.duty_u16(), 0)

    def test_invalid_calibration_raises(self):
        with self.assertRaises(ValueError):
            self.drv.DifferentialDrive(self.driver.motor_a, self.driver.motor_b, min_duty=1.0)
        with self.assertRaises(ValueError):
            self.drv.DifferentialDrive(self.driver.motor_a, self.driver.motor_b, left_trim=0.0)

    def test_context_manager_calls_standby(self):
        with self.chassis:
            self.chassis.drive(0.5, 0.5)
            self.assertFalse(self.driver.is_standby)
        self.assertTrue(self.driver.is_standby)


if __name__ == "__main__":
    unittest.main()
