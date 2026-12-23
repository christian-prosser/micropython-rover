"""Lightweight host-side fakes for MicroPython modules (`machine`, `pyb`, `micropython`, `time`, `asyncio`).

Allows running unit tests for device drivers under CPython on Windows without hardware.
"""

from __future__ import annotations

import asyncio as _real_asyncio
import sys
import time as _real_time
import types


class FakeClock:
    """Deterministic monotonic clock supporting MicroPython ticks/sleep APIs."""

    def __init__(self) -> None:
        self.now_ms = 0
        self.now_us = 0
        self.sleeps_ms: list[int] = []
        self.sleeps_us: list[int] = []

    def sleep_ms(self, ms: int) -> None:
        self.sleeps_ms.append(ms)
        self.now_ms += ms
        self.now_us += ms * 1000

    async def sleep_ms_async(self, ms: int) -> None:
        self.sleep_ms(ms)
        await _real_asyncio.sleep(0)

    def sleep_us(self, us: int) -> None:
        self.sleeps_us.append(us)
        self.now_us += us
        self.now_ms = self.now_us // 1000

    def ticks_ms(self) -> int:
        return self.now_ms

    def ticks_us(self) -> int:
        return self.now_us

    @staticmethod
    def ticks_add(ticks: int, delta: int) -> int:
        return ticks + delta

    @staticmethod
    def ticks_diff(ticks1: int, ticks2: int) -> int:
        return ticks1 - ticks2


class FakePin:
    IN = 0
    OUT = 1

    def __init__(self, pin_id, mode=-1, value=None, event_log=None):
        if isinstance(pin_id, FakePin):
            self.id = pin_id.id
            self._log = pin_id._log if event_log is None else event_log
        else:
            self.id = pin_id
            self._log = event_log
        self.mode = mode
        self._value = 0 if value is None else int(bool(value))
        if value is not None and self._log is not None:
            self._log.append(("pin", self.id, self._value))

    def init(self, mode=-1, value=None):
        self.mode = mode
        if value is not None:
            self.value(value)

    def value(self, val=None):
        if val is None:
            return self._value
        self._value = int(bool(val))
        if self._log is not None:
            self._log.append(("pin", self.id, self._value))
        return None


class FakePWM:
    def __init__(self, pin, *, freq=1000, duty_u16=0, event_log=None):
        self.pin = pin
        self._freq = freq
        self._duty_u16 = duty_u16
        self._log = event_log if event_log is not None else getattr(pin, "_log", None)
        self.deinitialized = False
        if self._log is not None:
            self._log.append(("pwm_init", getattr(pin, "id", pin), freq, duty_u16))

    def freq(self, value=None):
        if value is None:
            return self._freq
        self._freq = value
        return None

    def duty_u16(self, value=None):
        if value is None:
            return self._duty_u16
        self._duty_u16 = int(value)
        if self._log is not None:
            self._log.append(("pwm", getattr(self.pin, "id", self.pin), self._duty_u16))
        return None

    def deinit(self):
        self.deinitialized = True


class FakeI2C:
    def __init__(self, bus_id, freq=400_000):
        self.bus_id = bus_id
        self.freq = freq
        self.mem: dict[tuple[int, int], bytearray] = {}
        self.writes: list[tuple[int, int, bytes]] = []
        self.devices: list[int] = []

    def scan(self) -> list[int]:
        return list(self.devices)

    def readfrom_mem(self, addr: int, memaddr: int, nbytes: int) -> bytes:
        buf = bytearray(nbytes)
        self.readfrom_mem_into(addr, memaddr, buf)
        return bytes(buf)

    def readfrom_mem_into(self, addr: int, memaddr: int, buf: bytearray) -> None:
        if (addr, memaddr) in self.mem:
            data = self.mem[(addr, memaddr)]
            if callable(data):
                data = data(len(buf))
            if len(data) >= len(buf):
                buf[:] = data[: len(buf)]
                return
        for i in range(len(buf)):
            key = (addr, memaddr + i)
            if key not in self.mem:
                raise OSError(19, "ENODEV")
            val = self.mem[key]
            buf[i] = val[0] if isinstance(val, (bytes, bytearray)) else int(val)

    def writeto_mem(self, addr: int, memaddr: int, buf: bytes) -> None:
        raw = bytes(buf)
        self.writes.append((addr, memaddr, raw))
        for i, b in enumerate(raw):
            self.mem[(addr, memaddr + i)] = bytearray((b,))


class FakeUART:
    def __init__(self, uart_id, baudrate=9600, **kwargs):
        self.uart_id = uart_id
        self.baudrate = baudrate
        self.kwargs = kwargs
        self.rx_buffer = bytearray()
        self.tx_log: list[bytes] = []

    def feed_rx(self, data: bytes) -> None:
        self.rx_buffer.extend(data)

    def any(self) -> int:
        return len(self.rx_buffer)

    def read(self, nbytes: int | None = None) -> bytes | None:
        if not self.rx_buffer:
            return None
        if nbytes is None or nbytes >= len(self.rx_buffer):
            out = bytes(self.rx_buffer)
            self.rx_buffer.clear()
            return out
        out = bytes(self.rx_buffer[:nbytes])
        del self.rx_buffer[:nbytes]
        return out

    def readline(self) -> bytes | None:
        if not self.rx_buffer:
            return None
        idx = self.rx_buffer.find(b"\n")
        if idx == -1:
            out = bytes(self.rx_buffer)
            self.rx_buffer.clear()
            return out
        out = bytes(self.rx_buffer[: idx + 1])
        del self.rx_buffer[: idx + 1]
        return out

    def write(self, data: bytes | str) -> int:
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        self.tx_log.append(raw)
        return len(raw)


class FakeServo:
    def __init__(self, servo_id: int):
        self.servo_id = servo_id
        self._angle = 0
        self._pulse_width = 1500
        self._calibration = (640, 2420, 1500, 2470, 2200)
        self.history: list[tuple[int, int | None]] = []

    def angle(self, angle: int | None = None, time_ms: int | None = None):
        if angle is None:
            return self._angle
        self._angle = angle
        self.history.append((angle, time_ms))
        return None

    def pulse_width(self, value: int | None = None):
        if value is None:
            return self._pulse_width
        self._pulse_width = value
        return None

    def calibration(self, *args):
        if not args:
            return self._calibration
        if len(args) == 3:
            self._calibration = (
                args[0],
                args[1],
                args[2],
                self._calibration[3],
                self._calibration[4],
            )
        elif len(args) == 5:
            self._calibration = tuple(args)
        else:
            raise TypeError("calibration takes 0, 3, or 5 arguments")
        return None


class FakeLED:
    def __init__(self, idx: int):
        self.idx = idx
        self.state = False

    def on(self) -> None:
        self.state = True

    def off(self) -> None:
        self.state = False

    def toggle(self) -> None:
        self.state = not self.state


class FakeSwitch:
    def __init__(self) -> None:
        self.cb = None

    def callback(self, fn) -> None:
        self.cb = fn


def install_fakes():
    """Install fake MicroPython modules into sys.modules and return a test context.

    Call `ctx["restore"]()` (e.g. via `self.addCleanup(ctx["restore"])`) to
    restore patched `time`, `asyncio`, and `sys.modules` entries after each test.
    """
    clock = FakeClock()
    event_log: list[tuple] = []
    pulse_responses: list[int] = []
    i2c_buses: dict[int, FakeI2C] = {}
    uarts: dict[int, FakeUART] = {}
    servos: dict[int, FakeServo] = {}

    _sentinel = object()
    saved_time = {
        name: getattr(_real_time, name, _sentinel)
        for name in ("sleep_ms", "sleep_us", "ticks_ms", "ticks_us", "ticks_add", "ticks_diff")
    }
    saved_asyncio_sleep_ms = getattr(_real_asyncio, "sleep_ms", _sentinel)
    saved_modules = {
        name: sys.modules.get(name, _sentinel) for name in ("micropython", "machine", "pyb")
    }

    # Patch time and asyncio modules with MicroPython helpers
    _real_time.sleep_ms = clock.sleep_ms  # type: ignore[attr-defined]
    _real_time.sleep_us = clock.sleep_us  # type: ignore[attr-defined]
    _real_time.ticks_ms = clock.ticks_ms  # type: ignore[attr-defined]
    _real_time.ticks_us = clock.ticks_us  # type: ignore[attr-defined]
    _real_time.ticks_add = clock.ticks_add  # type: ignore[attr-defined]
    _real_time.ticks_diff = clock.ticks_diff  # type: ignore[attr-defined]
    _real_asyncio.sleep_ms = clock.sleep_ms_async  # type: ignore[attr-defined]

    # micropython fake
    mp_mod = types.ModuleType("micropython")
    mp_mod.const = lambda x: x  # type: ignore[attr-defined]
    scheduled: list[tuple] = []
    mp_mod.schedule = lambda fn, arg: scheduled.append((fn, arg))  # type: ignore[attr-defined]
    sys.modules["micropython"] = mp_mod

    # machine fake
    machine_mod = types.ModuleType("machine")

    class BoundPin(FakePin):
        def __init__(self, pin_id, mode=-1, value=None):
            super().__init__(pin_id, mode=mode, value=value, event_log=event_log)

    class BoundPWM(FakePWM):
        def __init__(self, pin, *, freq=1000, duty_u16=0):
            super().__init__(pin, freq=freq, duty_u16=duty_u16, event_log=event_log)

    def make_i2c(bus_id, freq=400_000):
        if bus_id not in i2c_buses:
            i2c_buses[bus_id] = FakeI2C(bus_id, freq=freq)
        return i2c_buses[bus_id]

    def make_uart(uart_id, baudrate=9600, **kwargs):
        if uart_id not in uarts:
            uarts[uart_id] = FakeUART(uart_id, baudrate=baudrate, **kwargs)
        return uarts[uart_id]

    def time_pulse_us(pin, pulse_level, timeout_us=1_000_000):
        if not pulse_responses:
            return -1
        return pulse_responses.pop(0)

    machine_mod.Pin = BoundPin  # type: ignore[attr-defined]
    machine_mod.PWM = BoundPWM  # type: ignore[attr-defined]
    machine_mod.I2C = make_i2c  # type: ignore[attr-defined]
    machine_mod.UART = make_uart  # type: ignore[attr-defined]
    machine_mod.time_pulse_us = time_pulse_us  # type: ignore[attr-defined]
    machine_mod.disable_irq = lambda: 1  # type: ignore[attr-defined]
    machine_mod.enable_irq = lambda state: None  # type: ignore[attr-defined]
    sys.modules["machine"] = machine_mod

    # pyb fake
    pyb_mod = types.ModuleType("pyb")

    def make_servo(servo_id: int) -> FakeServo:
        if servo_id not in servos:
            servos[servo_id] = FakeServo(servo_id)
        return servos[servo_id]

    pyb_mod.Servo = make_servo  # type: ignore[attr-defined]
    pyb_mod.LED = FakeLED  # type: ignore[attr-defined]
    pyb_mod.Switch = FakeSwitch  # type: ignore[attr-defined]
    sys.modules["pyb"] = pyb_mod

    def restore() -> None:
        for name, orig in saved_time.items():
            if orig is _sentinel:
                if hasattr(_real_time, name):
                    delattr(_real_time, name)
            else:
                setattr(_real_time, name, orig)
        if saved_asyncio_sleep_ms is _sentinel:
            if hasattr(_real_asyncio, "sleep_ms"):
                delattr(_real_asyncio, "sleep_ms")
        else:
            _real_asyncio.sleep_ms = saved_asyncio_sleep_ms  # type: ignore[attr-defined]
        for name, orig in saved_modules.items():
            if orig is _sentinel:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig  # type: ignore[assignment]

    return {
        "clock": clock,
        "event_log": event_log,
        "pulse_responses": pulse_responses,
        "i2c_buses": i2c_buses,
        "uarts": uarts,
        "servos": servos,
        "scheduled": scheduled,
        "restore": restore,
    }
