"""Host-side unit tests for SerialLink, Rover, and full shakedown smoke tests."""

from __future__ import annotations

import asyncio
import importlib
import struct
import sys
import unittest
from pathlib import Path

from tests.fakes import FakeUART, install_fakes

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = str(ROOT / "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)


class TestSerialLink(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        self.addCleanup(self.ctx["restore"])
        sys.modules.pop("lib.serial_link", None)
        self.bt_mod = importlib.import_module("lib.serial_link")
        self.uart = FakeUART(2, 9600)
        self.link = self.bt_mod.SerialLink(self.uart)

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
        small = self.bt_mod.SerialLink(self.uart, max_line_len=16)
        self.uart.feed_rx(b"x" * 32)
        self.assertIsNone(small.poll_line())
        self.uart.feed_rx(b"y" * 24 + b"\nHELLO\n")
        self.assertEqual(small.poll_line(), "HELLO")


class TestRoverAndShakedown(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        self.addCleanup(self.ctx["restore"])
        for name in (
            "rover",
            "shakedown",
            "config",
            "lib.tb6612fng",
            "lib.drive",
            "lib.ultrasonic",
            "lib.bmp180",
            "lib.mpu9150",
            "lib.servo",
            "lib.serial_link",
        ):
            sys.modules.pop(name, None)

    def test_importing_and_constructing_rover_is_completely_lazy(self):
        rover_mod = importlib.import_module("rover")
        self.assertEqual(self.ctx["event_log"], [])
        r = rover_mod.Rover()
        # Even constructing Rover() does not initialize motors/I2C/servos until accessed
        self.assertEqual(self.ctx["event_log"], [])
        self.assertEqual(self.ctx["i2c_buses"], {})
        self.assertEqual(self.ctx["servos"], {})
        r.safe_shutdown()
        self.assertEqual(self.ctx["event_log"], [])

    def test_rover_context_manager_parks_initialized_actuators(self):
        rover_mod = importlib.import_module("rover")
        with rover_mod.Rover() as r:
            r.drive.drive(0.5, 0.5)
            r.mount.look(20, 10)
            self.assertFalse(r.motors.is_standby)
        self.assertTrue(r.motors.is_standby)
        self.assertIsNone(r.mount.pan.angle())
        self.assertIsNone(r.mount.tilt.angle())

    def test_rover_scheduled_usr_switch(self):
        rover_mod = importlib.import_module("rover")
        r = rover_mod.Rover()
        r._on_usr_switch()
        self.assertEqual(len(self.ctx["scheduled"]), 1)

    def test_shakedown_smoke_all_components(self):
        sd_mod = importlib.import_module("shakedown")
        machine_mod = sys.modules["machine"]

        # Seed fake I2C bus 1 (BMP180) and bus 2 (MPU-9150 + AK8975)
        bus1 = machine_mod.I2C(1)
        bus1.devices = [0x77]
        bus1.mem[(0x77, 0xD0)] = bytearray((0x55,))
        bus1.mem[(0x77, 0xAA)] = bytearray(
            struct.pack(
                ">hhhHHHhhhhh", 408, -72, -14383, 32741, 32757, 23153, 6190, 4, -32768, -8711, 2868
            )
        )
        bus1.mem[(0x77, 0xF6)] = bytearray((0x5D, 0x23, 0x00))

        bus2 = machine_mod.I2C(2)
        bus2.devices = [0x68, 0x0C]
        bus2.mem[(0x68, 0x75)] = bytearray((0x68,))
        bus2.mem[(0x68, 0x1A)] = bytearray((0x00,))
        bus2.mem[(0x68, 0x1B)] = bytearray((0x00,))
        bus2.mem[(0x68, 0x1C)] = bytearray((0x00,))
        bus2.mem[(0x68, 0x37)] = bytearray((0x00,))
        bus2.mem[(0x68, 0x6A)] = bytearray((0x00,))
        bus2.mem[(0x68, 0x6B)] = bytearray((0x00,))
        bus2.mem[(0x68, 0x3B)] = bytearray(struct.pack(">hhhhhhh", 0, 0, 16384, 0, 0, 0, 0))
        bus2.mem[(0x68, 0x43)] = bytearray(struct.pack(">hhh", 0, 0, 0))
        bus2.mem[(0x0C, 0x10)] = bytearray((128, 128, 128))
        bus2.mem[(0x0C, 0x02)] = bytearray((0x01,))
        bus2.mem[(0x0C, 0x03)] = bytearray(struct.pack("<hhhB", 10, 20, 30, 0x00))

        self.ctx["pulse_responses"].extend([582, 582, 582])

        # Exercise every shakedown function end-to-end
        self.assertEqual(sd_mod.scan_i2c(), {1: [0x77], 2: [0x68, 0x0C]})
        sd_mod.test_leds(cycles=1, delay_ms=1)
        sd_mod.test_motors(speed=0.4, duration_ms=10)
        sd_mod.test_ultrasonic(count=1, samples=3)
        sd_mod.test_bmp180(count=1, delay_ms=0)
        sd_mod.test_mpu9150(count=1, delay_ms=0, calibrate=True)
        sd_mod.test_servos(span_deg=10, step_deg=10)

        uart2 = machine_mod.UART(2, 9600)
        uart2.feed_rx(b"PING\n")
        rx_count = sd_mod.test_bluetooth(duration_s=1)
        self.assertEqual(rx_count, 1)
        self.assertIn(b"ROVER READY\n", uart2.tx_log)
        self.assertIn(b"ECHO: PING\n", uart2.tx_log)


if __name__ == "__main__":
    unittest.main()
