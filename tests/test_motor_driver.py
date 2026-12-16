"""Host-side unit tests for sd/lib/motor_driver.py."""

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


class TestDualMotorDriver(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        sys.modules.pop("lib.motor_driver", None)
        self.md = importlib.import_module("lib.motor_driver")
        self.driver = self.md.DualMotorDriver()
        self.ctx["event_log"].clear()

    def test_init_starts_in_standby_zero_duty(self):
        self.assertEqual(self.driver._stby.value(), 0)
        self.assertEqual(self.driver._pwma.duty_u16(), 0)
        self.assertEqual(self.driver._pwmb.duty_u16(), 0)
        self.assertEqual(self.driver._pwma.freq(), 20_000)

    def test_cw_and_ccw_match_tb6612fng_truth_table(self):
        # CW: IN1=H, IN2=L
        self.driver.move(self.md.MOTOR_A, 50, self.md.DIR_CW)
        self.assertEqual(self.driver._stby.value(), 1)
        self.assertEqual(self.driver._ain1.value(), 1)
        self.assertEqual(self.driver._ain2.value(), 0)
        self.assertAlmostEqual(self.driver._pwma.duty_u16(), 65535 // 2, delta=1)

        # CCW: IN1=L, IN2=H
        self.driver.move(self.md.MOTOR_A, 100, self.md.DIR_CCW)
        self.assertEqual(self.driver._ain1.value(), 0)
        self.assertEqual(self.driver._ain2.value(), 1)
        self.assertEqual(self.driver._pwma.duty_u16(), 65535)

    def test_negative_speed_reverses_direction(self):
        self.driver.move(self.md.MOTOR_B, -50, self.md.DIR_CW)
        # Reversed CW -> CCW: IN1=L, IN2=H
        self.assertEqual(self.driver._bin1.value(), 0)
        self.assertEqual(self.driver._bin2.value(), 1)
        self.assertAlmostEqual(self.driver._pwmb.duty_u16(), 65535 // 2, delta=1)

    def test_direction_reversal_drops_pwm_before_toggling_pins(self):
        self.driver.set_speed(self.md.MOTOR_A, 80)
        self.ctx["event_log"].clear()

        self.driver.set_speed(self.md.MOTOR_A, -60)
        log = self.ctx["event_log"]
        # First PWM event on Y7 must drop duty to 0 BEFORE pin Y6/Y5 change
        pwm_zero_idx = log.index(("pwm", "Y7", 0))
        pin_change_indices = [
            i for i, e in enumerate(log) if e[0] == "pin" and e[1] in ("Y6", "Y5")
        ]
        self.assertTrue(pin_change_indices)
        self.assertLess(pwm_zero_idx, min(pin_change_indices))

    def test_stop_and_coast_leave_zero_duty_no_power_glitch(self):
        self.driver.set_speed(self.md.MOTOR_A, 100)
        self.driver.stop(self.md.MOTOR_A, brake_for_ms=25)

        self.assertEqual(self.ctx["clock"].sleeps_ms, [25])
        self.assertEqual(self.driver._pwma.duty_u16(), 0)
        self.assertEqual(self.driver._ain1.value(), 0)
        self.assertEqual(self.driver._ain2.value(), 0)

    def test_non_blocking_stop_default(self):
        self.driver.set_speed(self.md.MOTOR_AB, 75)
        self.driver.stop(self.md.MOTOR_AB)
        self.assertEqual(self.ctx["clock"].sleeps_ms, [])
        self.assertEqual(self.driver._pwma.duty_u16(), 0)
        self.assertEqual(self.driver._pwmb.duty_u16(), 0)

    def test_invert_channel_does_not_glitch_on_same_direction_updates(self):
        inv = self.md.DualMotorDriver(invert_a=True)
        inv.set_speed(self.md.MOTOR_A, 40)
        # Inverted +40 -> CCW (IN1=0, IN2=1)
        self.assertEqual(inv._ain1.value(), 0)
        self.assertEqual(inv._ain2.value(), 1)

        self.ctx["event_log"].clear()
        inv.set_speed(self.md.MOTOR_A, 60)
        # Should NOT drop PWM to 0 when staying in the same direction
        self.assertNotIn(("pwm", "Y7", 0), self.ctx["event_log"])

    def test_invalid_motor_raises(self):
        with self.assertRaises(ValueError):
            self.driver.set_speed(99, 50)


class TestDifferentialDrive(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        sys.modules.pop("lib.motor_driver", None)
        self.md = importlib.import_module("lib.motor_driver")
        self.driver = self.md.DualMotorDriver()
        self.chassis = self.md.DifferentialDrive(self.driver, min_duty=30)

    def test_arcade_normalizes_when_exceeding_max(self):
        # throttle=100, turn=50 -> raw (150, 50) -> normalized (100, 33.33)
        self.chassis.arcade(100, 50)
        # Left motor at 100 -> scaled to 100%
        self.assertEqual(self.driver._pwma.duty_u16(), 65535)
        # Right motor at 33.33 -> deadband scaled: 30 + (33.33/100)*70 = 53.33%
        expected_right = int(53.3333 * 65535 / 100)
        self.assertAlmostEqual(self.driver._pwmb.duty_u16(), expected_right, delta=5)

    def test_zero_command_stays_stopped_despite_min_duty(self):
        self.chassis.drive(0, 0)
        self.assertEqual(self.driver._pwma.duty_u16(), 0)
        self.assertEqual(self.driver._pwmb.duty_u16(), 0)


if __name__ == "__main__":
    unittest.main()
