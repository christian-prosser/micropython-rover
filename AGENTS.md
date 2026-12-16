# MicroPython Rover — Project & Agent Guide

This repository contains MicroPython firmware for a Pyboard-based wheeled rover.

> **TODO (Hardware Verification):** Confirm the silkscreen on the physical board (`PYBv1.0` vs `PYBv1.1`) before flashing firmware.
> - `PYBv1.0` uses an 8 MHz HSE crystal (`PYBV10` `.dfu`).
> - `PYBv1.1` uses a 12 MHz HSE crystal (`PYBV11` `.dfu`).
> - Currently assumed: **Pyboard v1.1 (`PYBV11`)** targeting **MicroPython v1.29.0**.

---

## Hardware & Pin Map

Derived from `diagrams/MicroPython Rover wiring diagram_bb.png` and `sd/lib/motor_driver.py`:

| Peripheral | Interface | Pyboard Pins | Notes |
| --- | --- | --- | --- |
| **TB6612FNG Dual Motor Driver** | GPIO + PWM | `STBY=X17`, `AIN1=Y6`, `AIN2=Y5`, `PWMA=Y7` (TIM12 CH1), `BIN1=X11`, `BIN2=X12`, `PWMB=Y8` (TIM12 CH2) | 3.7V LiPo drives VM/motors; logic on 3.3V |
| **BMP180 Barometer / Temp** | I2C Bus 1 (`X`) | `SCL=X9`, `SDA=X10` | 3.3V power, I2C addr `0x77` (119) |
| **MPU-9150 9-DOF IMU** | I2C Bus 2 (`Y`) | `SCL=Y9`, `SDA=Y10` | 3.3V power, MPU addr `0x68` (104), Mag addr `0x0C` (12) |
| **SRF04 / HC-SR04 Ultrasonic** | GPIO | `TRIG=Y3`, `ECHO=Y4` | VCC on `VIN` (5V); avoid `X5`/`X6` for echo without series resistor |
| **HC-05 Bluetooth Serial** | UART 2 | `TX=X3` (to HC-05 RXD), `RX=X4` (to HC-05 TXD) | Verify voltage divider / 3.3V tolerance on breakout |
| **Servos 1 & 2** | Servo headers | `Servo(1)=X1`, `Servo(2)=X2` | Powered from `VIN` |
| **Onboard LEDs & USR Switch** | Built-in | `pyb.LED(1..4)`, `pyb.Switch()` | Available on all Pyboard v1.x |
| **MicroSD Card** | SD slot | `/sd` | Holds `main.py`, `rover.py`, and `lib/` |

---

## Repository Layout

- `HARDWARE_TODO.md` — Open hardware questions, wiring safety checks, and bring-up calibration checklist.
- `flash/boot.py` — Runs on boot from internal flash (`/flash`). Configures `sys.path` and USB mode.
- `sd/config.py` — Single source of truth for pin assignments, I2C buses, motor calibration, servo limits, and UART settings.
- `sd/main.py` — Entry point run automatically after `boot.py`.
- `sd/rover.py` — Top-level `Rover` controller (lazy-initialized; no hardware side effects on import).
- `sd/shakedown.py` — Interactive per-component REPL diagnostics (`scan_i2c`, `test_motors`, `test_ultrasonic`, `test_bmp180`, `test_mpu9150`, `test_servos`, `test_bluetooth`).
- `sd/lib/` — Hardware drivers (`motor_driver.py`, `bmp180.py`, `mpu9150.py`, `ultrasonic.py`, `servo.py`, `bluetooth.py`).
- `tests/` — Host-side CPython `unittest` suite using lightweight MicroPython fakes (`tests/fakes.py`).
- `diagrams/` — Fritzing source (`.fzz`) and rendered breadboard wiring diagram (`.png`).
- `ref/` — Historical reference scripts and C snippets (excluded from linting/typechecking).
- `typings/` — Gitignored MicroPython v1.29.0 STM32 PYBv1.1 stubs (`micropython-stm32-pybv11-stubs` + `micropython-stdlib-stubs`).

---

## MicroPython API & Coding Guidelines

When writing or reviewing code in `flash/` and `sd/`:

1. **Check the installed stubs in `typings/`** whenever you need exact signatures, constants, or docstrings for `machine`, `pyb`, `micropython`, `time`, `asyncio`, `struct`, etc. They match MicroPython **v1.29.0** for `stm32` / `PYBV11`.
2. **Prefer modern portable MicroPython APIs** over legacy `pyb` APIs:
   - Use `machine.Pin`, `machine.I2C`, `machine.PWM` (supported on STM32 since v1.28), `machine.UART`, `machine.time_pulse_us` over `pyb.I2C` or raw busy-wait timer loops.
   - Use `time.sleep_ms()`, `time.sleep_us()`, `time.ticks_ms()`, `time.ticks_diff()` instead of `pyb.delay()` / `pyb.millis()` / `pyb.udelay()`.
   - Keep `pyb.LED`, `pyb.Switch`, `pyb.Servo`, `pyb.usb_mode`, and `pyb.Timer` where Pyboard-specific hardware helpers are clearer.
3. **Hard-IRQ safety**:
   - Never allocate heap memory, call blocking delays, or do I2C/UART I/O inside `pyb.Switch.callback`, `Pin.irq`, or `Timer` callbacks — doing so raises `MemoryError` or deadlocks.
   - Defer work using `micropython.schedule()` or handle button/sensor events cooperatively with `asyncio`.
4. **Concurrency**:
   - Use MicroPython's built-in `asyncio` (not `uasyncio`) for running motors, sensor polling, LED animations, and Bluetooth command loops concurrently.
5. **Memory & CPython differences**:
   - Do not import CPython-only standard library modules (e.g., `typing`, `dataclasses`, `pathlib`, `enum`, `threading`).
   - Use `micropython.const()` for compile-time integer constants.
   - Pre-allocate `bytearray` buffers and use `readinto`/`mem_read`/`readfrom_mem_into` in tight sensor loops.
   - `struct.unpack` enforces exact buffer lengths — use `buf[0]` or `'B'`/`'b'` for 1-byte values, never `'h'`/`'H'`.
6. **Imports that work both on-device and via `mpremote mount sd`**:
   - Keep `sd/lib` on `sys.path` or import explicitly from `lib.<module>` so code works identically whether booted from `/sd` or mounted at `/remote` via `mpremote mount sd`.

---

## Development & Verification Commands (Windows)

```powershell
# Sync host dev tools (mpremote, ruff, pyright)
uv sync

# Install/update MicroPython v1.29.0 PYBv1.1 type stubs into typings/
uv pip install -U micropython-stm32-pybv11-stubs --target typings

# Run host-side unit tests, lint, and static typecheck
uv run python -m unittest discover -s tests -v
uv run ruff check flash sd tests
uv run pyright

# Live-run local sd/ on the Pyboard over USB serial (no file copying!)
uv run mpremote mount sd + exec "import main"

# Interactive REPL (Ctrl-] to exit)
uv run mpremote repl

# Deploy files to board storage
uv run mpremote fs cp flash/boot.py :/flash/boot.py
uv run mpremote fs cp -r sd/. :/sd/
```
