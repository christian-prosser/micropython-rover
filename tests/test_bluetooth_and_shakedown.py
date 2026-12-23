"""Host-side unit tests for BluetoothLink, shakedown.py, and Rover."""

from __future__ import annotations

import asyncio
import importlib
import sys
import unittest
from pathlib import Path

from tests.fakes import FakeUART, install_fakes

ROOT = Path(__file__).resolve().parents[1]
SD_DIR = str(ROOT / "sd")
if SD_DIR not in sys.path:
    sys.path.insert(0, SD_DIR)


class TestBluetoothLink(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        sys.modules.pop("lib.bluetooth", None)
        self.bt_mod = importlib.import_module("lib.bluetooth")
        self.uart = FakeUART(2, 9600)
        self.link = self.bt_mod.BluetoothLink(self.uart)

    def test_poll_line_reassembles_partial_chunks(self):
        self.uart.feed_rx(b"DRIVE ")
        self.assertIsNone(self.link.poll_line())
        self.uart.feed_rx(b"0.5 -0.2\r\nPING\n")
        self.assertEqual(self.link.poll_line(), "DRIVE 0.5 -0.2")
        self.assertEqual(self.link.poll_line(), "PING")
        self.assertIsNone(self.link.poll_line())

    def test_readline_async_reads_line(self):
        self.uart.feed_rx(b"HELLO\n")
        line = asyncio.run(self.link.readline_async(poll_ms=5))
        self.assertEqual(line, "HELLO")

    def test_send_line_and_telemetry(self):
        self.link.send_line("OK")
        self.link.send_telemetry("IMU", gz=1.23456, ax=-0.5, id=7)
        self.assertEqual(self.uart.tx_log[0], b"OK\n")
        self.assertEqual(self.uart.tx_log[1], b"IMU ax=-0.500 gz=1.235 id=7\n")

    def test_oversized_lines_are_dropped_even_with_newline(self):
        small = self.bt_mod.BluetoothLink(self.uart, max_line_len=16)
        # Unterminated overflow
        self.uart.feed_rx(b"x" * 32)
        self.assertIsNone(small.poll_line())
        # Terminated overflow followed by valid line in same burst
        self.uart.feed_rx(b"y" * 24 + b"\nHELLO\n")
        self.assertEqual(small.poll_line(), "HELLO")


class TestShakedownAndRover(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        for name in ("rover", "shakedown", "config"):
            sys.modules.pop(name, None)

    def test_importing_rover_does_not_init_hardware(self):
        importlib.import_module("rover")
        self.assertEqual(self.ctx["event_log"], [])

    def test_rover_init_and_scheduled_usr_switch(self):
        rover_mod = importlib.import_module("rover")
        r = rover_mod.Rover()
        self.assertTrue(r.motors.is_standby)
        r._on_usr_switch()
        self.assertEqual(len(self.ctx["scheduled"]), 1)

    def test_shakedown_scan_i2c_reports_both_buses(self):
        sd_mod = importlib.import_module("shakedown")
        machine_mod = sys.modules["machine"]
        bus1 = machine_mod.I2C(1)
        bus2 = machine_mod.I2C(2)
        bus1.devices = [0x77]
        bus2.devices = [0x68, 0x0C]
        res = sd_mod.scan_i2c()
        self.assertEqual(res, {1: [0x77], 2: [0x68, 0x0C]})


if __name__ == "__main__":
    unittest.main()
