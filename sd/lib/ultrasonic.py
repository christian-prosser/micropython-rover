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
    def __init__(self, tPin, ePin, timeout_us=30_000):
        # WARNING: Don't use PA4-X5 or PA5-X6 as echo pin without a 1k resistor.
        self.triggerPin = tPin
        self.echoPin = ePin
        self.timeout_us = timeout_us

        # Init trigger pin (output, low)
        self.trigger = machine.Pin(self.triggerPin, machine.Pin.OUT, value=0)

        # Init echo pin (input)
        self.echo = machine.Pin(self.echoPin, machine.Pin.IN)

    def distance_in_inches(self):
        cm = self.distance_in_cm()
        if cm is None:
            return None
        return cm * 0.3937

    def distance_in_cm(self):
        # Ensure trigger starts low, then send a 10us pulse.
        self.trigger.value(0)
        time.sleep_us(2)
        self.trigger.value(1)
        time.sleep_us(10)
        self.trigger.value(0)

        # Measure duration of the high echo pulse in microseconds.
        duration_us = machine.time_pulse_us(self.echo, 1, self.timeout_us)
        if duration_us < 0:
            # -1: timed out waiting for pulse start; -2: timed out during pulse
            return None

        # Round-trip duration / 2 / 29.1 us per cm (speed of sound ~343 m/s)
        return (duration_us / 2) / 29.1
