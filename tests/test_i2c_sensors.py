"""Host-side unit tests for sd/lib/bmp180.py and sd/lib/mpu9150.py."""

from __future__ import annotations

import importlib
import struct
import sys
import unittest
from pathlib import Path

from tests.fakes import FakeI2C, install_fakes

ROOT = Path(__file__).resolve().parents[1]
SD_DIR = str(ROOT / "sd")
if SD_DIR not in sys.path:
    sys.path.insert(0, SD_DIR)


class TestBMP180(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        sys.modules.pop("lib.bmp180", None)
        self.mod = importlib.import_module("lib.bmp180")

    def _make_datasheet_i2c(self) -> FakeI2C:
        """Populate FakeI2C with the official Bosch BMP180 datasheet worked example."""
        i2c = FakeI2C(1)
        addr = 0x77
        i2c.mem[(addr, 0xD0)] = bytearray((0x55,))
        # AC1=408, AC2=-72, AC3=-14383, AC4=32741, AC5=32757, AC6=23153,
        # B1=6190, B2=4, MB=-32768, MC=-8711, MD=2868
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

        # Respond dynamically to 0xF6 reads depending on last command written to 0xF4
        def read_out(nbytes: int) -> bytes:
            last_cmd = i2c.mem[(addr, 0xF4)][0]
            if last_cmd == 0x2E:
                return struct.pack(">H", 27898)[:nbytes]
            # UP = 23843 at oss=0 -> MSB=0x5D, LSB=0x23, XLSB=0x00
            return bytes((0x5D, 0x23, 0x00))[:nbytes]

        i2c.mem[(addr, 0xF6)] = read_out  # type: ignore[assignment]
        return i2c

    def test_datasheet_worked_example(self):
        i2c = self._make_datasheet_i2c()
        bmp = self.mod.BMP180(i2c=i2c, oversample=0)
        temp_c, pressure_pa = bmp.read()
        self.assertAlmostEqual(temp_c, 15.0, places=1)
        self.assertAlmostEqual(pressure_pa, 69964.0, delta=2.0)

    def test_invalid_chip_id_raises(self):
        i2c = FakeI2C(1)
        i2c.mem[(0x77, 0xD0)] = bytearray((0x00,))
        with self.assertRaises(OSError):
            self.mod.BMP180(i2c=i2c)

    def test_invalid_oversample_raises(self):
        i2c = self._make_datasheet_i2c()
        with self.assertRaises(ValueError):
            self.mod.BMP180(i2c=i2c, oversample=5)


class TestMPU9150(unittest.TestCase):
    def setUp(self):
        self.ctx = install_fakes()
        sys.modules.pop("lib.mpu9150", None)
        self.mod = importlib.import_module("lib.mpu9150")

    def _make_imu_i2c(self) -> FakeI2C:
        i2c = FakeI2C(2)
        mpu = 0x68
        mag = 0x0C
        i2c.mem[(mpu, 0x75)] = bytearray((0x68,))  # WHO_AM_I
        i2c.mem[(mpu, 0x37)] = bytearray((0x00,))
        i2c.mem[(mpu, 0x6A)] = bytearray((0x00,))
        i2c.mem[(mpu, 0x6B)] = bytearray((0x00,))
        i2c.mem[(mpu, 0x1B)] = bytearray((0x00,))
        i2c.mem[(mpu, 0x1C)] = bytearray((0x00,))
        # Fuse ROM ASA = (128, 128, 128) -> correction (1.0, 1.0, 1.0)
        i2c.mem[(mag, 0x10)] = bytearray((128, 128, 128))
        # Mag ST1 = 0x03 (both DRDY=1 and DOR=1 to verify bitmask check!)
        i2c.mem[(mag, 0x02)] = bytearray((0x03,))
        # Mag HXL..HZH: raw little-endian (my=100, mx=200, mz=50)
        i2c.mem[(mag, 0x03)] = bytearray(struct.pack("<hhh", 100, 200, 50))
        # 14-byte IMU burst at 0x3B: ax=0, ay=0, az=16384 (1g at +/-2g),
        # raw_t=0 (35.0C), gx=131 (1 deg/s), gy=-131 (-1 deg/s), gz=262 (2 deg/s)
        burst = struct.pack(">hhhhhhh", 0, 0, 16384, 0, 131, -131, 262)
        i2c.mem[(mpu, 0x3B)] = bytearray(burst)
        i2c.mem[(mpu, 0x41)] = bytearray(burst[6:8])
        i2c.mem[(mpu, 0x43)] = bytearray(burst[8:14])
        return i2c

    def test_init_powers_down_mag_after_fuse_rom_and_sets_high_res(self):
        i2c = self._make_imu_i2c()
        imu = self.mod.MPU9150(i2c=i2c)
        self.assertEqual(imu.chip_id, 0x68)
        self.assertEqual(imu.accel_range(), 0)
        self.assertEqual(imu.gyro_range(), 0)
        self.assertEqual(imu.mag_correction, (1.0, 1.0, 1.0))

        # Verify AK8975 CNTL sequence: power-down (0x00), fuse-rom (0x0F), power-down (0x00)
        mag_cntl_writes = [w[2][0] for w in i2c.writes if w[0] == 0x0C and w[1] == 0x0A]
        self.assertEqual(mag_cntl_writes, [0x00, 0x0F, 0x00])

    def test_read_imu_14_byte_burst_and_gyro_bias(self):
        i2c = self._make_imu_i2c()
        imu = self.mod.MPU9150(i2c=i2c)
        ax, ay, az, temp_c, gx, gy, gz = imu.read_imu()
        self.assertAlmostEqual(ax, 0.0)
        self.assertAlmostEqual(ay, 0.0)
        self.assertAlmostEqual(az, 1.0)
        self.assertAlmostEqual(temp_c, 35.0)
        self.assertAlmostEqual(gx, 1.0)
        self.assertAlmostEqual(gy, -1.0)
        self.assertAlmostEqual(gz, 2.0)

        # Calibrating gyro while reading constant (1, -1, 2) should zero subsequent reads
        bias = imu.calibrate_gyro(samples=5, delay_ms=0)
        self.assertAlmostEqual(bias[0], 1.0)
        self.assertAlmostEqual(bias[1], -1.0)
        self.assertAlmostEqual(bias[2], 2.0)
        _, _, _, _, gx2, gy2, gz2 = imu.read_imu()
        self.assertAlmostEqual(gx2, 0.0)
        self.assertAlmostEqual(gy2, 0.0)
        self.assertAlmostEqual(gz2, 0.0)

    def test_mag_reads_with_dor_bit_and_times_out_when_not_ready(self):
        i2c = self._make_imu_i2c()
        imu = self.mod.MPU9150(i2c=i2c)
        mx, my, mz = imu.get_mag()
        # my_raw=100, mx_raw=200, mz_raw=50 -> (60.0, 30.0, -15.0) uT
        self.assertAlmostEqual(mx, 60.0)
        self.assertAlmostEqual(my, 30.0)
        self.assertAlmostEqual(mz, -15.0)

        # Now clear DRDY bit and verify timeout raises OSError instead of hanging
        i2c.mem[(0x0C, 0x02)] = bytearray((0x00,))
        with self.assertRaises(OSError):
            imu.get_mag(timeout_ms=5)


if __name__ == "__main__":
    unittest.main()
