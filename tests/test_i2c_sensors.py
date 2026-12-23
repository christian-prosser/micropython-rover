"""Host-side unit tests for BMP180 and MPU9150 I2C sensor drivers."""

from __future__ import annotations

import asyncio
import importlib
import struct
import sys
import unittest
from pathlib import Path

from tests.fakes import FakeI2C, install_fakes

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = str(ROOT / "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)


class TestBMP180(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        self.addCleanup(self.ctx["restore"])
        sys.modules.pop("lib.bmp180", None)
        self.mod = importlib.import_module("lib.bmp180")

    def _make_datasheet_i2c(self) -> FakeI2C:
        """Populate FakeI2C with the official Bosch BMP180 datasheet worked example."""
        i2c = FakeI2C(1)
        addr = 0x77
        i2c.mem[(addr, 0xD0)] = bytearray((0x55,))
        calib = struct.pack(
            ">hhhHHHhhhhh",
            408,
            -72,
            -14383,
            32741,
            32757,
            23153,
            6190,
            4,
            -32768,
            -8711,
            2868,
        )
        i2c.mem[(addr, 0xAA)] = bytearray(calib)

        def read_out(nbytes: int) -> bytes:
            last_cmd = i2c.mem[(addr, 0xF4)][0]
            if last_cmd == 0x2E:
                return struct.pack(">H", 27898)[:nbytes]
            return bytes((0x5D, 0x23, 0x00))[:nbytes]

        i2c.mem[(addr, 0xF6)] = read_out  # type: ignore[assignment]
        return i2c

    def test_datasheet_worked_example_sync_and_async(self):
        i2c = self._make_datasheet_i2c()
        bmp = self.mod.BMP180(i2c, oversample=0)

        temp_c, pressure_pa = bmp.read()
        self.assertAlmostEqual(temp_c, 15.0, places=1)
        self.assertAlmostEqual(pressure_pa, 69964.0, delta=2.0)

        temp_a, pressure_a = asyncio.run(bmp.read_async())
        self.assertAlmostEqual(temp_a, 15.0, places=1)
        self.assertAlmostEqual(pressure_a, 69964.0, delta=2.0)

        # Altitude helper is pure and does not trigger another I2C transaction
        writes_before = len(i2c.writes)
        alt = bmp.altitude_from_pressure(101325.0)
        self.assertAlmostEqual(alt, 0.0, places=3)
        self.assertEqual(len(i2c.writes), writes_before)

    def test_invalid_chip_id_raises(self):
        i2c = FakeI2C(1)
        i2c.mem[(0x77, 0xD0)] = bytearray((0x00,))
        with self.assertRaises(OSError):
            self.mod.BMP180(i2c)

    def test_invalid_oversample_raises(self):
        i2c = self._make_datasheet_i2c()
        with self.assertRaises(ValueError):
            self.mod.BMP180(i2c, oversample=5)


class TestMPU9150(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        self.addCleanup(self.ctx["restore"])
        sys.modules.pop("lib.mpu9150", None)
        self.mod = importlib.import_module("lib.mpu9150")

    def _make_imu_i2c(self, st2=0x00) -> FakeI2C:
        i2c = FakeI2C(2)
        mpu = 0x68
        mag = 0x0C
        i2c.mem[(mpu, 0x75)] = bytearray((0x68,))  # WHO_AM_I
        i2c.mem[(mpu, 0x19)] = bytearray((0x00,))  # SMPLRT_DIV
        i2c.mem[(mpu, 0x1A)] = bytearray((0x00,))  # CONFIG (DLPF)
        i2c.mem[(mpu, 0x1B)] = bytearray((0x00,))  # GYRO_CONFIG
        i2c.mem[(mpu, 0x1C)] = bytearray((0x00,))  # ACCEL_CONFIG
        i2c.mem[(mpu, 0x37)] = bytearray((0x00,))  # INT_PIN_CFG
        i2c.mem[(mpu, 0x6A)] = bytearray((0x00,))  # USER_CTRL
        i2c.mem[(mpu, 0x6B)] = bytearray((0x00,))  # PWR_MGMT_1
        # Fuse ROM ASA = (128, 128, 128) -> correction (1.0, 1.0, 1.0)
        i2c.mem[(mag, 0x10)] = bytearray((128, 128, 128))
        # Mag ST1 = 0x03 (DRDY=1 + DOR=1 to verify bitmask check)
        i2c.mem[(mag, 0x02)] = bytearray((0x03,))
        # 7 bytes at 0x03..0x09: raw little-endian (my=100, mx=200, mz=50) + ST2
        i2c.mem[(mag, 0x03)] = bytearray(struct.pack("<hhhB", 100, 200, 50, st2))
        # 14-byte IMU burst at 0x3B
        burst = struct.pack(">hhhhhhh", 0, 0, 16384, 0, 131, -131, 262)
        i2c.mem[(mpu, 0x3B)] = bytearray(burst)
        i2c.mem[(mpu, 0x41)] = bytearray(burst[6:8])
        i2c.mem[(mpu, 0x43)] = bytearray(burst[8:14])
        return i2c

    def test_init_configures_dlpf_ranges_and_mag_powerdown(self):
        i2c = self._make_imu_i2c()
        imu = self.mod.MPU9150(i2c)
        self.assertEqual(imu.chip_id, 0x68)
        self.assertEqual(imu.dlpf(), 3)
        self.assertEqual(imu.accel_range(), 0)
        self.assertEqual(imu.gyro_range(), 0)
        self.assertEqual(imu.mag_correction, (1.0, 1.0, 1.0))

        # Verify AK8975 CNTL sequence: power-down (0x00), fuse-rom (0x0F), power-down (0x00)
        mag_cntl_writes = [w[2][0] for w in i2c.writes if w[0] == 0x0C and w[1] == 0x0A]
        self.assertEqual(mag_cntl_writes, [0x00, 0x0F, 0x00])

    def test_invalid_who_am_i_raises(self):
        i2c = self._make_imu_i2c()
        i2c.mem[(0x68, 0x75)] = bytearray((0xFF,))
        with self.assertRaises(OSError):
            self.mod.MPU9150(i2c)

    def test_sample_rate_uses_dlpf_base_clock(self):
        i2c = self._make_imu_i2c()
        imu = self.mod.MPU9150(i2c, dlpf=3)  # 1 kHz base clock
        self.assertAlmostEqual(imu.sample_rate(100), 100.0)
        imu.dlpf(0)  # 8 kHz base clock
        self.assertAlmostEqual(imu.sample_rate(1000), 1000.0)

    def test_read_imu_14_byte_burst_and_gyro_bias(self):
        i2c = self._make_imu_i2c()
        imu = self.mod.MPU9150(i2c)
        ax, ay, az, temp_c, gx, gy, gz = imu.read_imu()
        self.assertAlmostEqual(ax, 0.0)
        self.assertAlmostEqual(ay, 0.0)
        self.assertAlmostEqual(az, 1.0)
        self.assertAlmostEqual(temp_c, 35.0)
        self.assertAlmostEqual(gx, 1.0)
        self.assertAlmostEqual(gy, -1.0)
        self.assertAlmostEqual(gz, 2.0)

        bias = imu.calibrate_gyro(samples=5, delay_ms=0)
        self.assertAlmostEqual(bias[0], 1.0)
        self.assertAlmostEqual(bias[1], -1.0)
        self.assertAlmostEqual(bias[2], 2.0)
        _, _, _, _, gx2, gy2, gz2 = imu.read_imu()
        self.assertAlmostEqual(gx2, 0.0)
        self.assertAlmostEqual(gy2, 0.0)
        self.assertAlmostEqual(gz2, 0.0)

    def test_mag_sync_async_overflow_and_timeout(self):
        i2c = self._make_imu_i2c(st2=0x00)
        imu = self.mod.MPU9150(i2c)
        mx, my, mz = imu.get_mag()
        self.assertAlmostEqual(mx, 60.0)
        self.assertAlmostEqual(my, 30.0)
        self.assertAlmostEqual(mz, -15.0)

        mx_a, my_a, mz_a = asyncio.run(imu.get_mag_async())
        self.assertAlmostEqual(mx_a, 60.0)
        self.assertAlmostEqual(my_a, 30.0)
        self.assertAlmostEqual(mz_a, -15.0)

        # ST2 HOFL overflow bit (0x08) must raise OSError
        i2c.mem[(0x0C, 0x03)] = bytearray(struct.pack("<hhhB", 100, 200, 50, 0x08))
        with self.assertRaises(OSError):
            imu.get_mag()

        # Timeout when DRDY stays 0
        i2c.mem[(0x0C, 0x02)] = bytearray((0x00,))
        with self.assertRaises(OSError):
            imu.get_mag(timeout_ms=5)


if __name__ == "__main__":
    unittest.main()
