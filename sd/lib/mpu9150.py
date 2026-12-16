"""InvenSense MPU-9150 9-DOF IMU driver (MPU-6050 accel/gyro + AK8975 magnetometer).

Modernized for MicroPython v1.29+:
- Uses `machine.I2C` and pre-allocated buffers (`readfrom_mem_into`)
- Defaults to I2C bus 2 ('Y': Y9/Y10) matching the rover wiring diagram
- Defaults to highest-resolution rover ranges (+/-2g, +/-250 deg/s)
- Follows AK8975 power-down sequence after Fuse ROM read and adds read timeouts
- Provides atomic 14-byte `read_imu()` burst for synchronized sensor fusion
"""

import asyncio
import struct
import time

import machine
from micropython import const

_MPU_ADDRS = (0x68, 0x69)
_MAG_ADDR = const(0x0C)

# MPU-9150 registers
_REG_SMPLRT_DIV = const(0x19)
_REG_GYRO_CONFIG = const(0x1B)
_REG_ACCEL_CONFIG = const(0x1C)
_REG_INT_PIN_CFG = const(0x37)
_REG_ACCEL_XOUT_H = const(0x3B)
_REG_TEMP_OUT_H = const(0x41)
_REG_GYRO_XOUT_H = const(0x43)
_REG_USER_CTRL = const(0x6A)
_REG_PWR_MGMT_1 = const(0x6B)
_REG_WHO_AM_I = const(0x75)

# AK8975 magnetometer registers
_MAG_ST1 = const(0x02)
_MAG_HXL = const(0x03)
_MAG_CNTL = const(0x0A)
_MAG_ASAX = const(0x10)

_MAG_MODE_POWER_DOWN = const(0x00)
_MAG_MODE_SINGLE = const(0x01)
_MAG_MODE_FUSE_ROM = const(0x0F)

_ACCEL_SCALES = (16384.0, 8192.0, 4096.0, 2048.0)  # LSB / g for +/-2, 4, 8, 16g
_GYRO_SCALES = (131.0, 65.5, 32.8, 16.4)  # LSB / (deg/s) for +/-250, 500, 1000, 2000
_MAG_UT_PER_LSB = 0.3  # AK8975 sensitivity: 0.3 uT/LSB (13-bit mode)


class MPU9150:
    """Driver for the InvenSense MPU-9150 9-DOF IMU."""

    def __init__(
        self,
        side_str="Y",
        no_of_dev=1,
        i2c=None,
        accel_range=0,
        gyro_range=0,
    ):
        if i2c is not None:
            self._i2c = i2c
        else:
            if side_str == "X":
                bus = 1
            elif side_str == "Y":
                bus = 2
            else:
                raise ValueError("side_str must be 'X' or 'Y'")
            self._i2c = machine.I2C(bus)

        if no_of_dev not in (1, 2):
            raise ValueError("no_of_dev must be 1 or 2")

        self.mpu_addr = _MPU_ADDRS[no_of_dev - 1]
        self.mag_addr = _MAG_ADDR

        # Pre-allocated buffers for hot-path reads
        self._buf1 = bytearray(1)
        self._buf2 = bytearray(2)
        self._buf6 = bytearray(6)
        self._buf14 = bytearray(14)

        self.chip_id = self._read_u8(self.mpu_addr, _REG_WHO_AM_I)
        self._ar = 0
        self._gr = 0
        self.gyro_bias = (0.0, 0.0, 0.0)

        self.wake()
        self.passthrough(True)
        self.mag_correction = self._read_mag_corrections()
        self.accel_range(accel_range)
        self.gyro_range(gyro_range)

    def _read_u8(self, dev_addr, reg):
        self._i2c.readfrom_mem_into(dev_addr, reg, self._buf1)
        return self._buf1[0]

    def _write_u8(self, dev_addr, reg, value):
        self._buf1[0] = value & 0xFF
        self._i2c.writeto_mem(dev_addr, reg, self._buf1)

    def wake(self):
        """Wake the MPU-9150 using the X-gyro PLL clock source."""
        self._write_u8(self.mpu_addr, _REG_PWR_MGMT_1, 0x01)

    def sleep(self):
        """Put the MPU-9150 into low-power sleep mode."""
        self._write_u8(self.mpu_addr, _REG_PWR_MGMT_1, 0x40)

    def passthrough(self, mode=None):
        """Enable/disable I2C bypass so the AK8975 magnetometer is accessible on the main bus."""
        if mode is True:
            self._write_u8(self.mpu_addr, _REG_INT_PIN_CFG, 0x02)
            self._write_u8(self.mpu_addr, _REG_USER_CTRL, 0x00)
        elif mode is False:
            self._write_u8(self.mpu_addr, _REG_INT_PIN_CFG, 0x00)
            self._write_u8(self.mpu_addr, _REG_USER_CTRL, 0x00)
        elif mode is not None:
            raise ValueError("mode must be True, False, or None")
        return bool(self._read_u8(self.mpu_addr, _REG_INT_PIN_CFG) & 0x02)

    def sample_rate(self, rate=None):
        """Get or set gyro sample rate in Hz (base clock 8000 Hz with DLPF off)."""
        gyro_rate = 8000
        if rate is not None:
            if rate <= 0:
                raise ValueError("rate must be > 0")
            rate_div = int(gyro_rate / rate - 1)
            if rate_div > 255:
                rate_div = 255
            elif rate_div < 0:
                rate_div = 0
            self._write_u8(self.mpu_addr, _REG_SMPLRT_DIV, rate_div)
        return gyro_rate / (self._read_u8(self.mpu_addr, _REG_SMPLRT_DIV) + 1)

    def accel_range(self, range_idx=None):
        """Get or set accelerometer range: 0=+/-2g, 1=+/-4g, 2=+/-8g, 3=+/-16g."""
        if range_idx is not None:
            if range_idx not in (0, 1, 2, 3):
                raise ValueError("accel_range must be 0, 1, 2, or 3")
            self._write_u8(self.mpu_addr, _REG_ACCEL_CONFIG, range_idx << 3)
        self._ar = (self._read_u8(self.mpu_addr, _REG_ACCEL_CONFIG) >> 3) & 0x03
        return self._ar

    def gyro_range(self, range_idx=None):
        """Get or set gyro range: 0=+/-250, 1=+/-500, 2=+/-1000, 3=+/-2000 deg/s."""
        if range_idx is not None:
            if range_idx not in (0, 1, 2, 3):
                raise ValueError("gyro_range must be 0, 1, 2, or 3")
            self._write_u8(self.mpu_addr, _REG_GYRO_CONFIG, range_idx << 3)
        self._gr = (self._read_u8(self.mpu_addr, _REG_GYRO_CONFIG) >> 3) & 0x03
        return self._gr

    def read_imu(self):
        """Atomically read accel (g), temperature (C), and gyro (deg/s) in one 14-byte burst.

        Returns `(ax, ay, az, temp_c, gx, gy, gz)` with `self.gyro_bias` subtracted.
        """
        self._i2c.readfrom_mem_into(self.mpu_addr, _REG_ACCEL_XOUT_H, self._buf14)
        ax, ay, az, raw_t, gx, gy, gz = struct.unpack_from(">hhhhhhh", self._buf14)
        a_scale = _ACCEL_SCALES[self._ar]
        g_scale = _GYRO_SCALES[self._gr]
        bx, by, bz = self.gyro_bias
        return (
            ax / a_scale,
            ay / a_scale,
            az / a_scale,
            raw_t / 340.0 + 35.0,
            gx / g_scale - bx,
            gy / g_scale - by,
            gz / g_scale - bz,
        )

    def get_temperature(self):
        """Return internal die temperature in degrees C."""
        self._i2c.readfrom_mem_into(self.mpu_addr, _REG_TEMP_OUT_H, self._buf2)
        raw = struct.unpack_from(">h", self._buf2)[0]
        return raw / 340.0 + 35.0

    def get_accel(self):
        """Return `(ax, ay, az)` in g."""
        self._i2c.readfrom_mem_into(self.mpu_addr, _REG_ACCEL_XOUT_H, self._buf6)
        ax, ay, az = struct.unpack_from(">hhh", self._buf6)
        scale = _ACCEL_SCALES[self._ar]
        return (ax / scale, ay / scale, az / scale)

    def get_gyro(self):
        """Return `(gx, gy, gz)` in deg/s with `self.gyro_bias` subtracted."""
        self._i2c.readfrom_mem_into(self.mpu_addr, _REG_GYRO_XOUT_H, self._buf6)
        gx, gy, gz = struct.unpack_from(">hhh", self._buf6)
        scale = _GYRO_SCALES[self._gr]
        bx, by, bz = self.gyro_bias
        return (gx / scale - bx, gy / scale - by, gz / scale - bz)

    def calibrate_gyro(self, samples=100, delay_ms=5):
        """Measure stationary zero-rate gyro bias and store in `self.gyro_bias`.

        Keep the rover completely still while running this.
        """
        if samples <= 0:
            raise ValueError("samples must be > 0")
        sx = 0.0
        sy = 0.0
        sz = 0.0
        scale = _GYRO_SCALES[self._gr]
        for _ in range(samples):
            self._i2c.readfrom_mem_into(self.mpu_addr, _REG_GYRO_XOUT_H, self._buf6)
            gx, gy, gz = struct.unpack_from(">hhh", self._buf6)
            sx += gx / scale
            sy += gy / scale
            sz += gz / scale
            if delay_ms > 0:
                time.sleep_ms(delay_ms)
        self.gyro_bias = (sx / samples, sy / samples, sz / samples)
        return self.gyro_bias

    def _read_mag_corrections(self):
        """Read AK8975 sensitivity adjustment values from Fuse ROM and return to power-down."""
        self._write_u8(self.mag_addr, _MAG_CNTL, _MAG_MODE_POWER_DOWN)
        time.sleep_ms(1)
        self._write_u8(self.mag_addr, _MAG_CNTL, _MAG_MODE_FUSE_ROM)
        time.sleep_ms(1)
        data = self._i2c.readfrom_mem(self.mag_addr, _MAG_ASAX, 3)
        # AK8975 datasheet requires returning to power-down before any other mode
        self._write_u8(self.mag_addr, _MAG_CNTL, _MAG_MODE_POWER_DOWN)
        time.sleep_ms(1)
        return (
            ((data[0] - 128) * 0.5) / 128.0 + 1.0,
            ((data[1] - 128) * 0.5) / 128.0 + 1.0,
            ((data[2] - 128) * 0.5) / 128.0 + 1.0,
        )

    def _unpack_mag_uT(self):
        # AK8975 axes are rotated relative to MPU-6050 accel/gyro axes:
        # MPU_X = MAG_Y, MPU_Y = MAG_X, MPU_Z = -MAG_Z
        my_raw, mx_raw, mz_raw = struct.unpack_from("<hhh", self._buf6)
        cx, cy, cz = self.mag_correction
        return (
            mx_raw * cx * _MAG_UT_PER_LSB,
            my_raw * cy * _MAG_UT_PER_LSB,
            -mz_raw * cz * _MAG_UT_PER_LSB,
        )

    def get_mag(self, timeout_ms=50):
        """Trigger a single magnetometer measurement and return `(mx, my, mz)` in uT.

        Raises `OSError` on I2C failure or timeout.
        """
        self._write_u8(self.mag_addr, _MAG_CNTL, _MAG_MODE_SINGLE)
        deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
        while not (self._read_u8(self.mag_addr, _MAG_ST1) & 0x01):
            if time.ticks_diff(deadline, time.ticks_ms()) <= 0:
                raise OSError("AK8975 magnetometer read timed out")
            time.sleep_ms(1)
        self._i2c.readfrom_mem_into(self.mag_addr, _MAG_HXL, self._buf6)
        return self._unpack_mag_uT()

    async def get_mag_async(self, timeout_ms=50):
        """Cooperatively trigger and read `(mx, my, mz)` in uT under `asyncio`."""
        self._write_u8(self.mag_addr, _MAG_CNTL, _MAG_MODE_SINGLE)
        deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
        while not (self._read_u8(self.mag_addr, _MAG_ST1) & 0x01):
            if time.ticks_diff(deadline, time.ticks_ms()) <= 0:
                raise OSError("AK8975 magnetometer read timed out")
            await asyncio.sleep_ms(1)
        self._i2c.readfrom_mem_into(self.mag_addr, _MAG_HXL, self._buf6)
        return self._unpack_mag_uT()
