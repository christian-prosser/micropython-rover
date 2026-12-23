"""Bosch BMP180 barometric pressure and temperature sensor driver.

References:
- Bosch Sensortec BMP180 Datasheet (BST-BMP180-DS000-09):
  https://cdn-shop.adafruit.com/datasheets/BST-BMP180-DS000-09.pdf
- MicroPython `machine.I2C` API (v1.29):
  https://docs.micropython.org/en/v1.29.0/library/machine.I2C.html

Key Details (per datasheet):
- I2C address: 0x77 (7-bit, fixed); Chip ID register 0xD0 == 0x55
- Operating supply: 1.8V–3.6V (3.3V logic/power; NOT 5V-tolerant)
- Calibration EEPROM: 11x 16-bit coefficients at 0xAA–0xBF (Section 3.4)
- Compensation math: Section 3.5 / Figure 4 (verified against worked example:
  UT=27898, UP=23843 at oss=0 -> 15.0 C, 69964 Pa)
- Altitude uses the International Standard Atmosphere (ISA) barometric formula
  with sea-level reference `baseline_pa=101325.0` Pa (Section 3.6).
"""

import asyncio
import struct
import time

from micropython import const

_BMP180_ADDR = const(0x77)
_REG_CHIP_ID = const(0xD0)
_EXPECTED_CHIP_ID = const(0x55)
_REG_CALIB_START = const(0xAA)
_REG_CTRL_MEAS = const(0xF4)
_REG_OUT_MSB = const(0xF6)

_CMD_TEMP = b"\x2e"
_CMD_PRESSURE = (b"\x34", b"\x74", b"\xb4", b"\xf4")
# Conversion wait times in ms for oversampling settings 0..3 (datasheet Table 3)
_PRESSURE_DELAYS_MS = (5, 8, 14, 26)


def pressure_to_altitude(pressure_pa, baseline_pa=101325.0):
    """Convert barometric pressure (Pa) to altitude (m) using the ISA formula."""
    if pressure_pa <= 0.0 or baseline_pa <= 0.0:
        return 0.0
    return 44330.0 * (1.0 - (pressure_pa / baseline_pa) ** (1.0 / 5.255))


class BMP180:
    """Driver for the Bosch BMP180 temperature and pressure sensor.

    Pass a pre-constructed `machine.I2C` instance so bus ownership stays centralized.
    Use `read()` (sync) or `read_async()` (cooperative `asyncio`) to fetch fresh
    `(temperature_c, pressure_pa)` tuples without redundant conversions.
    """

    def __init__(
        self,
        i2c,
        addr=_BMP180_ADDR,
        oversample=3,
        baseline=101325.0,
    ):
        self._i2c = i2c
        self.addr = addr
        self.baseline = float(baseline)
        self._oversample = 3
        self.oversample = oversample

        # Pre-allocated read buffers to avoid heap churn
        self._buf1 = bytearray(1)
        self._buf2 = bytearray(2)
        self._buf3 = bytearray(3)

        self._i2c.readfrom_mem_into(self.addr, _REG_CHIP_ID, self._buf1)
        self.chip_id = self._buf1[0]
        if self.chip_id != _EXPECTED_CHIP_ID:
            raise OSError("Unexpected BMP180 chip ID: 0x{:02x}".format(self.chip_id))

        # Read all 11 16-bit calibration coefficients in one 22-byte burst
        calib = self._i2c.readfrom_mem(self.addr, _REG_CALIB_START, 22)
        (
            self._AC1,
            self._AC2,
            self._AC3,
            self._AC4,
            self._AC5,
            self._AC6,
            self._B1,
            self._B2,
            self._MB,
            self._MC,
            self._MD,
        ) = struct.unpack(">hhhHHHhhhhh", calib)

    @property
    def oversample(self):
        return self._oversample

    @oversample.setter
    def oversample(self, value):
        if value not in (0, 1, 2, 3):
            raise ValueError("oversample must be 0, 1, 2, or 3")
        self._oversample = value

    def _compute_b5(self, ut):
        x1 = ((ut - self._AC6) * self._AC5) >> 15
        x2 = int((self._MC << 11) / (x1 + self._MD))
        return x1 + x2

    def _compensate_pressure(self, up, b5):
        oss = self._oversample
        b6 = b5 - 4000
        x1 = (self._B2 * ((b6 * b6) >> 12)) >> 11
        x2 = (self._AC2 * b6) >> 11
        x3 = x1 + x2
        b3 = (((self._AC1 * 4 + x3) << oss) + 2) >> 2
        x1 = (self._AC3 * b6) >> 13
        x2 = (self._B1 * ((b6 * b6) >> 12)) >> 16
        x3 = ((x1 + x2) + 2) >> 2
        b4 = (self._AC4 * (x3 + 32768)) >> 15
        b7 = (up - b3) * (50000 >> oss)
        if b7 < 0x80000000:
            p = (b7 * 2) // b4
        else:
            p = (b7 // b4) * 2
        x1 = (p >> 8) * (p >> 8)
        x1 = (x1 * 3038) >> 16
        x2 = (-7357 * p) >> 16
        return p + ((x1 + x2 + 3791) >> 4)

    def _unpack_temp_and_b5(self):
        ut = (self._buf2[0] << 8) | self._buf2[1]
        b5 = self._compute_b5(ut)
        return (((b5 + 8) >> 4) / 10.0, b5)

    def _unpack_pressure(self, b5):
        oss = self._oversample
        up = ((self._buf3[0] << 16) | (self._buf3[1] << 8) | self._buf3[2]) >> (8 - oss)
        return float(self._compensate_pressure(up, b5))

    def read(self):
        """Read fresh `(temperature_c, pressure_pa)` synchronously."""
        self._i2c.writeto_mem(self.addr, _REG_CTRL_MEAS, _CMD_TEMP)
        time.sleep_ms(5)
        self._i2c.readfrom_mem_into(self.addr, _REG_OUT_MSB, self._buf2)
        temp_c, b5 = self._unpack_temp_and_b5()

        oss = self._oversample
        self._i2c.writeto_mem(self.addr, _REG_CTRL_MEAS, _CMD_PRESSURE[oss])
        time.sleep_ms(_PRESSURE_DELAYS_MS[oss])
        self._i2c.readfrom_mem_into(self.addr, _REG_OUT_MSB, self._buf3)
        pressure_pa = self._unpack_pressure(b5)
        return (temp_c, pressure_pa)

    async def read_async(self):
        """Read fresh `(temperature_c, pressure_pa)` cooperatively under `asyncio`."""
        self._i2c.writeto_mem(self.addr, _REG_CTRL_MEAS, _CMD_TEMP)
        await asyncio.sleep_ms(5)
        self._i2c.readfrom_mem_into(self.addr, _REG_OUT_MSB, self._buf2)
        temp_c, b5 = self._unpack_temp_and_b5()

        oss = self._oversample
        self._i2c.writeto_mem(self.addr, _REG_CTRL_MEAS, _CMD_PRESSURE[oss])
        await asyncio.sleep_ms(_PRESSURE_DELAYS_MS[oss])
        self._i2c.readfrom_mem_into(self.addr, _REG_OUT_MSB, self._buf3)
        pressure_pa = self._unpack_pressure(b5)
        return (temp_c, pressure_pa)

    def altitude_from_pressure(self, pressure_pa):
        """Convert a pressure reading (Pa) to altitude (m) using `self.baseline`."""
        return pressure_to_altitude(pressure_pa, self.baseline)
