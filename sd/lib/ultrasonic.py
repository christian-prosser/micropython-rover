##
# Ultrasonic library for MicroPython's pyboard.
# Compatible with HC-SR04 and SRF04.
#
# Copyright 2014 - Sergio Conde Gómez <skgsergio@gmail.com>
# Improved by Mithru Vigneshwara
# Modernized for MicroPython v1.29+ using machine.Pin and machine.time_pulse_us.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
##

import time

import machine


class Ultrasonic:
    """Driver for HC-SR04 / SRF04 ultrasonic distance sensors.

    Uses `machine.time_pulse_us` with a configurable timeout (never hangs on
    missed echoes), enforces a minimum acoustic settling cooldown between pings,
    and supports multi-sample median filtering to reject outliers.
    """

    def __init__(self, tPin, ePin, timeout_us=30_000, cooldown_ms=60):
        # WARNING: Don't use PA4-X5 or PA5-X6 as echo pin without a 1k resistor.
        # Y4 (PB9) is 5V-tolerant on STM32F405 in digital input mode.
        self.triggerPin = tPin
        self.echoPin = ePin
        self.timeout_us = timeout_us
        self.cooldown_ms = cooldown_ms
        self._last_ping_ms = None

        self.trigger = machine.Pin(self.triggerPin, machine.Pin.OUT, value=0)
        self.echo = machine.Pin(self.echoPin, machine.Pin.IN)

    def _wait_cooldown(self):
        if self._last_ping_ms is None or self.cooldown_ms <= 0:
            return
        elapsed = time.ticks_diff(time.ticks_ms(), self._last_ping_ms)
        remaining = self.cooldown_ms - elapsed
        if remaining > 0:
            time.sleep_ms(remaining)

    def distance_in_cm(self, samples=1):
        """Measure distance in centimetres.

        When `samples > 1`, takes multiple pings and returns the median of valid
        readings to reject stray acoustic reflections. Returns `None` if all
        attempts time out.
        """
        if samples <= 1:
            return self._ping_cm()

        readings = []
        for _ in range(samples):
            val = self._ping_cm()
            if val is not None:
                readings.append(val)

        if not readings:
            return None

        readings.sort()
        mid = len(readings) // 2
        if len(readings) % 2 == 1:
            return readings[mid]
        return (readings[mid - 1] + readings[mid]) / 2

    def _ping_cm(self):
        self._wait_cooldown()

        # Ensure trigger starts low, then send a 10us pulse.
        self.trigger.value(0)
        time.sleep_us(2)
        self.trigger.value(1)
        time.sleep_us(10)
        self.trigger.value(0)

        duration_us = machine.time_pulse_us(self.echo, 1, self.timeout_us)
        self._last_ping_ms = time.ticks_ms()

        if duration_us < 0:
            # -1: timed out waiting for pulse start; -2: timed out during pulse
            return None

        # Round-trip duration / 2 / 29.1 us per cm (speed of sound ~343 m/s at 20 C)
        return (duration_us / 2) / 29.1

    def distance_in_inches(self, samples=1):
        cm = self.distance_in_cm(samples=samples)
        if cm is None:
            return None
        return cm * 0.3937
