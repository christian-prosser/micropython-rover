"""
mpu9150 is a MicroPython module for the InvenSense MPU9150 sensor.
It measures acceleration, turn rate and the magnetic field in three axes.

The MIT License (MIT)
Copyright (c) 2014 Sebastian Plamauer, oeplse@gmail.com
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
"""
# 25 Oct 2014 includes magnetometer corrections and support for non-blocking read
# Fixes to passthrough method.
# Modernized for MicroPython v1.29+ (machine.I2C, exact struct byte sizes).

from struct import unpack as unp

import machine


class MPU9150:
    """
    Module for the MPU9150 9DOF IMU. Pass 'X' or 'Y' according to which side
    the sensor is connected to (or pass an existing machine.I2C instance).
    Pass 1 for the first, 2 for the second connected sensor.
    By default interrupts are disabled while reading or writing to the device.
    """

    _mpu_addr = (104, 105)  # 0x68, 0x69
    _mag_addr = 12  # 0x0C
    _I2Cerror = "I2C communication failure"

    def __init__(self, side_str=None, no_of_dev=None, disable_interrupts=None, i2c=None):
        if i2c is not None:
            self._mpu_i2c = i2c
        else:
            if side_str == "X":
                side = 1
            elif side_str == "Y":
                side = 2
            else:
                print("pass either X or Y, defaulting to X")
                side = 1
            self._mpu_i2c = machine.I2C(side)

        if no_of_dev is None:
            print("pass either 1 or 2, defaulting to 1")
            no_of_dev = 1

        self.mag_ready = False
        self.disable_interrupts = False
        self.mpu_addr = int(self._mpu_addr[no_of_dev - 1])
        self.mag_addr = self._mag_addr
        self.chip_id = self._read(1, 0x75, self.mpu_addr)[0]

        if disable_interrupts is True:
            self.disable_interrupts = True
        elif disable_interrupts is False:
            self.disable_interrupts = False
        else:
            print("pass either True or False, defaulting to True")
            self.disable_interrupts = True

        self._ar = 3
        self._gr = 3

        self.wake()
        self.passthrough(True)  # Enable magnetometer access on main I2C bus
        self.mag_correction = (1.0, 1.0, 1.0)
        try:
            self.mag_correction = self._get_mag_corrections()
        except OSError:
            print(MPU9150._I2Cerror)
        self.accel_range(3)
        self.gyro_range(3)

    def _read(self, count, memaddr, devaddr):
        """Perform an I2C register read. Caller should trap OSError."""
        irq_state = 0
        if self.disable_interrupts:
            irq_state = machine.disable_irq()
        try:
            return self._mpu_i2c.readfrom_mem(devaddr, memaddr, count)
        finally:
            if self.disable_interrupts:
                machine.enable_irq(irq_state)

    def _write(self, data, memaddr, devaddr):
        """Perform an I2C register write. Caller should trap OSError."""
        buf = bytes((data,)) if isinstance(data, int) else data
        irq_state = 0
        if self.disable_interrupts:
            irq_state = machine.disable_irq()
        try:
            self._mpu_i2c.writeto_mem(devaddr, memaddr, buf)
        finally:
            if self.disable_interrupts:
                machine.enable_irq(irq_state)

    def wake(self):
        """Wakes the device."""
        try:
            self._write(0x01, 0x6B, self.mpu_addr)
        except OSError:
            print(MPU9150._I2Cerror)
        return "awake"

    def sleep(self):
        """Sets the device to sleep mode."""
        try:
            self._write(0x40, 0x6B, self.mpu_addr)
        except OSError:
            print(MPU9150._I2Cerror)
        return "asleep"

    def passthrough(self, mode=None):
        """Returns passthrough mode, pass True or False to activate/deactivate."""
        try:
            if mode is None:
                pass
            elif mode is True:
                self._write(0x02, 0x37, self.mpu_addr)
                self._write(0x00, 0x6A, self.mpu_addr)
            elif mode is False:
                self._write(0x00, 0x37, self.mpu_addr)
                self._write(0x00, 0x6A, self.mpu_addr)
            else:
                print("pass either True or False")

            return bool(self._read(1, 0x37, self.mpu_addr)[0] & 0x02)
        except OSError:
            print(MPU9150._I2Cerror)
            return None

    def sample_rate(self, rate=None):
        """
        Returns the sample rate or sets it to the passed arg in Hz. Note that
        not all sample rates are possible. Check the return value to see which
        rate was actually set.
        """
        gyro_rate = 8000  # Hz
        try:
            if rate is not None:
                rate_div = int(gyro_rate / rate - 1)
                if rate_div > 255:
                    rate_div = 255
                elif rate_div < 0:
                    rate_div = 0
                self._write(rate_div, 0x19, self.mpu_addr)

            return gyro_rate / (self._read(1, 0x19, self.mpu_addr)[0] + 1)
        except OSError:
            return None

    def accel_range(self, accel_range=None):
        """
        Returns the accelerometer range or sets it to the passed arg.
        Pass:               0   1   2   3
        for range +/-:      2   4   8   16  g
        """
        try:
            if accel_range is not None:
                ar = (0x00, 0x08, 0x10, 0x18)
                try:
                    self._write(ar[accel_range], 0x1C, self.mpu_addr)
                except IndexError:
                    print("accel_range can only be 0, 1, 2 or 3")
            ari = self._read(1, 0x1C, self.mpu_addr)[0] // 8
        except OSError:
            ari = None
        if ari is not None:
            self._ar = ari
        return ari

    def gyro_range(self, gyro_range=None):
        """
        Returns the gyroscope range or sets it to the passed arg.
        Pass:               0   1   2    3
        for range +/-:      250 500 1000 2000  degrees/second
        """
        try:
            if gyro_range is not None:
                gr = (0x00, 0x08, 0x10, 0x18)
                try:
                    self._write(gr[gyro_range], 0x1B, self.mpu_addr)
                except IndexError:
                    print("gyro_range can only be 0, 1, 2 or 3")
            gri = self._read(1, 0x1B, self.mpu_addr)[0] // 8
        except OSError:
            gri = None
        if gri is not None:
            self._gr = gri
        return gri

    def get_temperature_raw(self):
        """Returns the temperature in bytes."""
        try:
            return self._read(2, 0x41, self.mpu_addr)
        except OSError:
            return b"\x00\x00"

    def get_temperature(self):
        """Returns the temperature in degrees C."""
        return unp(">h", self.get_temperature_raw())[0] / 340 + 35

    def get_accel_raw(self):
        """Returns the accelerations on xyz in bytes."""
        try:
            return self._read(6, 0x3B, self.mpu_addr)
        except OSError:
            return b"\x00\x00\x00\x00\x00\x00"

    def get_accel(self, xyz=None):
        """
        Returns the accelerations on axes passed in arg. Pass 'xyz' or any
        subset of this string. None defaults to 'xyz'.
        """
        if xyz is None:
            xyz = "xyz"
        scale = (16384, 8192, 4096, 2048)
        raw = self.get_accel_raw()
        axyz = {
            "x": unp(">h", raw[0:2])[0] / scale[self._ar],
            "y": unp(">h", raw[2:4])[0] / scale[self._ar],
            "z": unp(">h", raw[4:6])[0] / scale[self._ar],
        }
        return [axyz[char] for char in xyz]

    def get_gyro_raw(self):
        """Returns the turn rate on xyz in bytes."""
        try:
            return self._read(6, 0x43, self.mpu_addr)
        except OSError:
            return b"\x00\x00\x00\x00\x00\x00"

    def get_gyro(self, xyz=None):
        """
        Returns the turn rate on axes passed in arg in deg/s. Pass 'xyz' or any
        subset of this string. None defaults to 'xyz'.
        """
        if xyz is None:
            xyz = "xyz"
        scale = (131, 65.5, 32.8, 16.4)
        raw = self.get_gyro_raw()
        gxyz = {
            "x": unp(">h", raw[0:2])[0] / scale[self._gr],
            "y": unp(">h", raw[2:4])[0] / scale[self._gr],
            "z": unp(">h", raw[4:6])[0] / scale[self._gr],
        }
        return [gxyz[char] for char in xyz]

    def get_mag_raw(self):
        """Returns the magnetometer readings on xyz in bytes."""
        try:
            if not self.mag_ready:  # Blocking read, trigger mag and wait
                self._write(0x01, 0x0A, self.mag_addr)
                while self._read(1, 0x02, self.mag_addr) != b"\x01":
                    pass
            mxyz = self._read(6, 0x03, self.mag_addr)
            self.mag_ready = False
        except OSError:
            mxyz = b"\x00\x00\x00\x00\x00\x00"
        return mxyz

    def get_mag_status(self):
        """
        Support for non-blocking magnetometer reads. Returns a closure.
        The first call initiates the hardware and returns None.
        Subsequent calls test the mag status: not ready None, ready 1, error 2.
        """
        init = True

        def make_magread():
            nonlocal init
            try:
                if init:
                    self._write(0x01, 0x0A, self.mag_addr)
                    init = False
                    return None
                if self._read(1, 0x02, self.mag_addr) == b"\x01":
                    self.mag_ready = True
                    return 1
                return None
            except OSError:
                return 2

        return make_magread

    def _get_mag_corrections(self):
        """
        Read magnetometer correction values from ROM. Perform the maths as described
        on page 59 of the register map and store the results.
        """
        self._write(0x0F, 0x0A, self.mag_addr)
        data = self._read(3, 0x10, self.mag_addr)
        x = (0.5 * (data[0] - 128)) / 128 + 1
        y = (0.5 * (data[1] - 128)) / 128 + 1
        z = (0.5 * (data[2] - 128)) / 128 + 1
        return (x, y, z)

    def get_mag(self, xyz=None):
        """
        Returns the compass data on axes passed in arg in uT. Pass 'xyz' or any
        subset of this string. None defaults to 'xyz'.
        """
        if xyz is None:
            xyz = "xyz"
        scale = 3.33198
        raw = self.get_mag_raw()  # Note axis twiddling
        mxyz = {
            "y": unp("<h", raw[0:2])[0] * self.mag_correction[1] / scale,
            "x": unp("<h", raw[2:4])[0] * self.mag_correction[0] / scale,
            "z": -unp("<h", raw[4:6])[0] * self.mag_correction[2] / scale,
        }
        return [mxyz[char] for char in xyz]
