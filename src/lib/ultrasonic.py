"""HC-SR04 / Devantech SRF04 ultrasonic rangefinder driver for MicroPython.

References:
- Devantech SRF04 Technical Specification:
  https://www.robot-electronics.co.uk/htm/srf04tech.htm
- MicroPython `machine.time_pulse_us` API (v1.29):
  https://docs.micropython.org/en/v1.29.0/library/machine.html#machine.time_pulse_us

Key Timing & Electrical Details:
- Supply: 5V (`VIN`), ~30 mA active; 40 kHz 8-cycle ultrasonic burst.
- Trigger: >= 10 us HIGH pulse; Echo: HIGH pulse width proportional to round-trip time.
- Range: ~3 cm to 3–4 m; default 30,000 us timeout (~5 m) prevents lockups.
- Cycle time: >= 60 ms cooldown between pings avoids phantom echoes from prior pings.
- 5V echo safety: on Pyboard STM32F405, `Y4` (PB9) is 5V-tolerant in digital input
  mode; never connect a 5V ECHO output to `X5` (PA4) or `X6` (PA5) without a divider.
- Distance conversion uses dry-air speed of sound `c = 331.3 + 0.606 * temp_c` (m/s).
"""

import asyncio
import time

import machine


def _median(values):
    values.sort()
    mid = len(values) // 2
    if len(values) % 2 == 1:
        return values[mid]
    return (values[mid - 1] + values[mid]) / 2.0


def _us_to_cm(duration_us, temp_c=20.0):
    # Speed of sound in dry air: c = 331.3 + 0.606 * T (m/s) -> cm/us = c / 10_000
    speed_cm_per_us = (331.3 + 0.606 * temp_c) / 10_000.0
    return (duration_us / 2.0) * speed_cm_per_us


class Ultrasonic:
    """Driver for HC-SR04 / SRF04 ultrasonic distance sensors."""

    def __init__(self, trigger_pin, echo_pin, timeout_us=30_000, cooldown_ms=60):
        # WARNING: On Pyboard v1.x, Y4 (PB9) is 5V-tolerant in digital input mode;
        # never use X5 (PA4) or X6 (PA5) for a 5V ECHO line without a voltage divider.
        self.timeout_us = timeout_us
        self.cooldown_ms = cooldown_ms
        self._last_ping_ms = None

        self.trigger = machine.Pin(trigger_pin, machine.Pin.OUT, value=0)
        self.echo = machine.Pin(echo_pin, machine.Pin.IN)

    def _cooldown_remaining_ms(self):
        if self._last_ping_ms is None or self.cooldown_ms <= 0:
            return 0
        elapsed = time.ticks_diff(time.ticks_ms(), self._last_ping_ms)
        remaining = self.cooldown_ms - elapsed
        return remaining if remaining > 0 else 0

    def _trigger_and_measure_cm(self, temp_c=20.0):
        self.trigger.value(0)
        time.sleep_us(2)
        self.trigger.value(1)
        time.sleep_us(10)
        self.trigger.value(0)

        duration_us = machine.time_pulse_us(self.echo, 1, self.timeout_us)
        self._last_ping_ms = time.ticks_ms()

        if duration_us < 0:
            # -1: timed out waiting for echo start; -2: timed out during echo pulse
            return None
        return _us_to_cm(duration_us, temp_c=temp_c)

    def distance_cm(self, samples=1, temp_c=20.0):
        """Measure distance in centimetres (median across `samples` valid pings)."""
        if samples <= 1:
            rem = self._cooldown_remaining_ms()
            if rem > 0:
                time.sleep_ms(rem)
            return self._trigger_and_measure_cm(temp_c=temp_c)

        readings = []
        for _ in range(samples):
            rem = self._cooldown_remaining_ms()
            if rem > 0:
                time.sleep_ms(rem)
            val = self._trigger_and_measure_cm(temp_c=temp_c)
            if val is not None:
                readings.append(val)
        return _median(readings) if readings else None

    def distance_m(self, samples=1, temp_c=20.0):
        """Measure distance in metres (returns `None` on timeout)."""
        cm = self.distance_cm(samples=samples, temp_c=temp_c)
        return None if cm is None else cm / 100.0

    async def distance_cm_async(self, samples=1, temp_c=20.0):
        """Measure distance in centimetres, yielding to `asyncio` during echo cooldowns."""
        if samples <= 1:
            rem = self._cooldown_remaining_ms()
            if rem > 0:
                await asyncio.sleep_ms(rem)
            return self._trigger_and_measure_cm(temp_c=temp_c)

        readings = []
        for _ in range(samples):
            rem = self._cooldown_remaining_ms()
            if rem > 0:
                await asyncio.sleep_ms(rem)
            val = self._trigger_and_measure_cm(temp_c=temp_c)
            if val is not None:
                readings.append(val)
        return _median(readings) if readings else None

    async def distance_m_async(self, samples=1, temp_c=20.0):
        """Measure distance in metres cooperatively under `asyncio`."""
        cm = await self.distance_cm_async(samples=samples, temp_c=temp_c)
        return None if cm is None else cm / 100.0
