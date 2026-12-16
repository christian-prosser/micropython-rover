"""Bosch BMP180 barometric pressure and temperature sensor driver.

Datasheet: BST-BMP180-DS000-09
Default I2C address: 0x77 (119), Chip ID at 0xD0: 0x55.
"""

import asyncio
import struct
import time

import machine
from micropython import const

_BMP180_ADDR = const(0x77)
_REG_CHIP_ID = const(0xD0)
_EXPECTED_CHIP_ID = const(0x55)
_REG_CALIB_START = const(0xAA)
_REG_CTRL_MEAS = const(0xF4)
_REG_OUT_MSB = const(0xF6)
_CMD_TEMP = b"\x2e"

# Conversion wait times in ms for oversampling settings 0..3 (datasheet Table 3)
_PRESSURE_DELAYS_MS = (5, 8, 14, 26)


class BMP180:
    """Driver for the Bosch BMP180 temperature and pressure sensor."""

    def __init__(
        self,
        side_str="X",
        i2c=None,
        addr=_BMP180_ADDR,
        oversample=3,
        baseline=101325.0,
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

        self.addr = addr
        self.baseline = float(baseline)
        self._oversample = 3
        self.oversample_sett = oversample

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
    def oversample_sett(self):
        return self._oversample

    @oversample_sett.setter
    def oversample_sett(self, value):
        if value not in (0, 1, 2, 3):
            raise ValueError("oversample_sett must be 0, 1, 2, or 3")
        self._oversample = value

    def compvaldump(self):
        """Return a list of all EEPROM calibration values and oversampling setting."""
        return [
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
            self._oversample,
        ]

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

    def _read_raw_temp(self):
        self._i2c.writeto_mem(self.addr, _REG_CTRL_MEAS, _CMD_TEMP)
        time.sleep_ms(5)
        self._i2c.readfrom_mem_into(self.addr, _REG_OUT_MSB, self._buf2)
        return (self._buf2[0] << 8) | self._buf2[1]

    def _read_raw_pressure(self):
        oss = self._oversample
        self._i2c.writeto_mem(self.addr, _REG_CTRL_MEAS, bytes((0x34 + (oss << 6),)))
        time.sleep_ms(_PRESSURE_DELAYS_MS[oss])
        self._i2c.readfrom_mem_into(self.addr, _REG_OUT_MSB, self._buf3)
        return ((self._buf3[0] << 16) | (self._buf3[1] << 8) | self._buf3[2]) >> (8 - oss)

    def read(self):
        """Read fresh `(temperature_c, pressure_pa)` synchronously."""
        ut = self._read_raw_temp()
        b5 = self._compute_b5(ut)
        temp_c = ((b5 + 8) >> 4) / 10.0

        up = self._read_raw_pressure()
        pressure_pa = float(self._compensate_pressure(up, b5))
        return (temp_c, pressure_pa)

    async def read_async(self):
        """Read fresh `(temperature_c, pressure_pa)` cooperatively under `asyncio`."""
        self._i2c.writeto_mem(self.addr, _REG_CTRL_MEAS, _CMD_TEMP)
        await asyncio.sleep_ms(5)
        self._i2c.readfrom_mem_into(self.addr, _REG_OUT_MSB, self._buf2)
        ut = (self._buf2[0] << 8) | self._buf2[1]
        b5 = self._compute_b5(ut)
        temp_c = ((b5 + 8) >> 4) / 10.0

        oss = self._oversample
        self._i2c.writeto_mem(self.addr, _REG_CTRL_MEAS, bytes((0x34 + (oss << 6),)))
        await asyncio.sleep_ms(_PRESSURE_DELAYS_MS[oss])
        self._i2c.readfrom_mem_into(self.addr, _REG_OUT_MSB, self._buf3)
        up = ((self._buf3[0] << 16) | (self._buf3[1] << 8) | self._buf3[2]) >> (8 - oss)
        pressure_pa = float(self._compensate_pressure(up, b5))
        return (temp_c, pressure_pa)

    @property
    def temperature(self):
        """Temperature in degrees C."""
        ut = self._read_raw_temp()
        b5 = self._compute_b5(ut)
        return ((b5 + 8) >> 4) / 10.0

    @property
    def pressure(self):
        """Pressure in Pascals (Pa)."""
        _, pressure_pa = self.read()
        return pressure_pa

    @property
    def altitude(self):
        """Estimated altitude in meters relative to `self.baseline` (Pa)."""
        p = self.pressure
        if p <= 0 or self.baseline <= 0:
            return 0.0
        return 44330.0 * (1.0 - (p / self.baseline) ** (1.0 / 5.255))
