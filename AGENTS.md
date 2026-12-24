# MicroPython Rover — Project & Agent Guide

This repository contains MicroPython firmware for a **Pyboard v1.0 (`PYBV10`)** tracked rover.

- **Board:** Pyboard v1.0 (`PYBV10`, STM32F405RGT6, 168 MHz, 192 KB RAM, ~95 KB usable `/flash`, 8 MHz HSE crystal, MCP1802 LDO max **10V** on `V+`/`VIN`, no underside JST battery pads).
- **Chassis & Drivetrain:** Tamiya 70098 Universal Plate (160×60 mm) + 70143 Universal Arm Set, Tamiya 70229 Track & Wheel Set (32 mm drive sprockets, ~100.5 mm/rev), and Tamiya 70097 Twin-Motor Gearbox (2× mirrored FA-130 1.5–3.0V brushed DC motors, ~150 mA no-load / ~2.1 A stall at 3V, 58.2:1 or 203.7:1 gear ratio; skid-steer tracks).
- **Firmware target:** **MicroPython v1.29.0** (`PYBV10-*.dfu` — never flash `PYBV11`).
- **Type stubs:** `micropython-stm32-pybv11-stubs` (v1.29.0) — PyPI has no separate `pybv10` stub package, and v1.0/v1.1 share the exact same STM32F405RGT6 MCU, pinout, and APIs.

---

## Hardware & Pin Map

Derived from `diagrams/MicroPython Rover wiring diagram_bb.png` and `src/config.py`:

| Peripheral | Interface | Pyboard Pins | Notes |
| --- | --- | --- | --- |
| **TB6612FNG Dual Motor Driver** | GPIO + PWM (20 kHz) | `STBY=X17`, `AIN1=Y6`, `AIN2=Y5`, `PWMA=Y7` (TIM12 CH1), `BIN1=X11`, `BIN2=X12`, `PWMB=Y8` (TIM12 CH2) | **Check `TODO.md`**: diagram has `STBY=X17` (USR switch conflict), `VCC=VIN` (move to `3V3`), and missing Pyboard `GND` link |
| **BMP180 Barometer / Temp** | I2C Bus 1 (`X`) | `SCL=X9`, `SDA=X10` | 3.3V power, I2C addr `0x77` (119) |
| **MPU-9150 9-DOF IMU** | I2C Bus 2 (`Y`) | `SCL=Y9`, `SDA=Y10` | 3.3V power, MPU addr `0x68` (104), Mag addr `0x0C` (12) |
| **SRF04 / HC-SR04 Ultrasonic** | GPIO | `TRIG=Y3`, `ECHO=Y4` | VCC on `VIN` (5V); `Y4` is 5V-tolerant; avoid `X5`/`X6` |
| **HC-05 Bluetooth Serial** | UART 2 | `TX=X3` (to HC-05 RXD), `RX=X4` (to HC-05 TXD) | Verify VCC rating (`3V3` vs `VIN`) on breakout |
| **ServoCity SPT50 Pan/Tilt (2× Hitec HS-55)** | Servo headers | `Servo(1)=X1`, `Servo(2)=X2` | Powered from `VIN` (4.8–6.0V); **SPT50 pan has a 2:1 overdrive gear ratio** (`±45°` servo ≈ `±90°` turret); tilt is direct-drive |
| **Onboard LEDs & USR Switch** | Built-in | `pyb.LED(1..4)`, `pyb.Switch()` | Available on all Pyboard v1.x |
| **Internal Flash & SanDisk 16 GB microSD** | `/flash` (code), `/sd` (logs) | Built-in flash (~95 KB on PYBv1.0) + 16 GB SD | Deploy `src/` to `/flash`; create `/flash/SKIPSD` so Pyboard boots `/flash` while SD is inserted for on-demand logging |
| **Spare (unused)** | — | Feetech FS90R continuous servo | Not currently wired (speed-controlled via `pyb.Servo.speed(-100..100)` if used later) |

---

## Repository Layout

- `TODO.md` — Open hardware questions, wiring safety checks, bring-up calibration checklist, and planned software roadmap.
- `src/` — All device firmware deployed to `/flash/` (~95 KB limit on PYBv1.0; see `src/boot.py` for escalation options: `.mpy` via `mpy-cross`, frozen modules, or `/sd` boot).
  - `src/boot.py` — Minimal Pyboard boot script.
  - `src/main.py` — Entry point run automatically after `boot.py`.
  - `src/config.py` — Single source of truth for pin assignments, I2C buses, motor calibration, servo limits, and UART settings.
  - `src/rover.py` — Lazy-initialized `Rover` hardware container and top-level controller (zero hardware side effects on import or `Rover()` construction).
  - `src/shakedown.py` — Interactive per-component REPL diagnostics (`scan_i2c`, `test_leds`, `test_motors`, `test_ultrasonic`, `test_bmp180`, `test_mpu9150`, `test_servos`, `test_bluetooth`).
  - `src/lib/` — Self-contained hardware drivers (part-named: `tb6612fng.py`, `bmp180.py`, `mpu9150.py`) and hardware-agnostic abstractions (role-named: `drive.py`, `ultrasonic.py`, `servo.py`, `serial_link.py`) with explicit hardware injection.
- `tests/` — Host-side CPython `unittest` suite using lightweight MicroPython fakes (`tests/fakes.py`).
- `diagrams/` — Fritzing source (`.fzz`) and rendered breadboard wiring diagram (`.png`).
- `ref/` — Historical reference scripts and C snippets (excluded from linting/typechecking).
- `typings/` — Gitignored MicroPython v1.29.0 STM32 PYBv1.1 stubs (`micropython-stm32-pybv11-stubs` + `micropython-stdlib-stubs`).

---

## MicroPython API & Coding Guidelines

When writing or reviewing code in `src/`:

1. **Check the installed stubs in `typings/`** whenever you need exact signatures, constants, or docstrings for `machine`, `pyb`, `micropython`, `time`, `asyncio`, `struct`, etc. They match MicroPython **v1.29.0** for `stm32` / `PYBV11`.
2. **Keep drivers pure and injected**:
   - Generic drivers in `src/lib/` take pre-constructed `machine.I2C`, `machine.UART`, or pin arguments — never hardcode rover pinouts or bus IDs inside `src/lib/`.
   - Centralize all pins/calibration in `src/config.py` and hardware assembly in `src/rover.py`.
3. **Prefer modern portable MicroPython APIs** over legacy `pyb` APIs:
   - Use `machine.Pin`, `machine.I2C`, `machine.PWM` (supported on STM32 since v1.28), `machine.UART`, `machine.time_pulse_us`.
   - Use `time.sleep_ms()`, `time.sleep_us()`, `time.ticks_ms()`, `time.ticks_diff()`.
   - Keep `pyb.LED`, `pyb.Switch`, `pyb.Servo`, `pyb.usb_mode`, and `pyb.SDCard` where Pyboard-specific hardware helpers are clearer.
4. **Hard-IRQ safety**:
   - Never allocate heap memory, call blocking delays, or do I2C/UART I/O inside `pyb.Switch.callback`, `Pin.irq`, or `Timer` callbacks — doing so raises `MemoryError` or deadlocks.
   - Defer work using `micropython.schedule()` or handle events cooperatively with `asyncio`.
5. **Concurrency**:
   - Use MicroPython's built-in `asyncio` (not `uasyncio`) for concurrent motor, sensor, and Bluetooth loops. Keep low-level actuator methods non-blocking.
6. **Memory, Flash Budget & CPython differences**:
   - Do not import CPython-only standard library modules (e.g., `typing`, `dataclasses`, `pathlib`, `enum`, `threading`).
   - Use `micropython.const()` for compile-time integer constants.
   - Pre-allocate `bytearray` buffers and use `readfrom_mem_into` / in-place buffer slicing in tight sensor/UART loops.
   - `struct.unpack` enforces exact buffer lengths — use `buf[0]` or `'B'`/`'b'` for 1-byte values, never `'h'`/`'H'`.
   - Mind the ~95 KB internal `/flash` limit on PYBv1.0 (see `src/boot.py` for `.mpy` / frozen / `/sd` escalation paths).
7. **Strict package imports (`from lib.<module> import ...`)**:
   - Never add `src/lib` to `sys.path` (avoids double-importing modules under two names). Always import drivers as `from lib.<module> import ...` so code works identically on `/flash` and via `mpremote mount src`.

---

## Development & Verification Commands (Windows)

```powershell
# Sync host dev tools (mpremote, ruff, pyright)
uv sync

# Install/update MicroPython v1.29.0 PYBv1.1 type stubs into typings/
uv pip install -U micropython-stm32-pybv11-stubs --target typings

# Run host-side unit tests (-B avoids creating CPython __pycache__ in src/), lint, and typecheck
uv run python -B -m unittest discover -s tests -v
uv run ruff check src tests
uv run pyright

# Live-run local src/ on the Pyboard over USB serial (no file copying!)
uv run mpremote mount src + exec "import main"

# Interactive REPL (Ctrl-] to exit)
uv run mpremote repl

# Deploy files to board internal flash
uv run mpremote fs cp -r src/. :/flash/
```
