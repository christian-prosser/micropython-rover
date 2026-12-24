# micropython-rover

MicroPython firmware for a **Pyboard v1.0 (`PYBV10`, STM32F405RGT6)** tracked rover built with the [Tamiya 70229 Track & Wheel Set (32 mm sprockets)](https://www.tamiya.com/english/products/70229/index.html), [Tamiya 70097 Twin-Motor Gearbox](https://www.tamiya.com/english/products/70097/index.html), and [Tamiya 70098 Universal Plate](https://www.tamiya.com/english/products/70098/index.html) / [70143 Universal Arm Set](https://www.tamiya.com/english/products/70143/index.html), targeting **MicroPython v1.29.0**.

> See [`TODO.md`](TODO.md) for wiring safety checks, bench bring-up calibrations, and the planned feature roadmap.

---

## Quick Start (Windows)

### 1. Install Host Tooling (`uv`)

```powershell
winget install --id=astral-sh.uv -e
```

Restart your terminal so `uv` is on `PATH`, then sync the dev environment (`mpremote`, `ruff`, `pyright`) and install the MicroPython v1.29.0 STM32 type stubs:

```powershell
uv sync
uv pip install -U micropython-stm32-pybv11-stubs --target typings
```

*(Note: PyPI does not publish a separate `pybv10` stub package; `micropython-stm32-pybv11-stubs` targets the exact same STM32F405RGT6 MCU, pinout, and v1.29.0 APIs.)*

---

### 2. Flash Latest Firmware to the Pyboard v1.0 (v1.29.0)

1. **Download the latest standard `PYBV10` `.dfu` build** (8 MHz crystal — do **not** flash `PYBV11`):
   - PYBv1.0: https://micropython.org/download/PYBV10/
2. **Enter DFU bootloader mode**:
   - *Via REPL (if currently booting)*: run `import machine; machine.bootloader()`.
   - *Via hardware jumper*: unplug USB, jumper **`BOOT0`** to **`3V3`**, then reconnect USB.
3. **Install WinUSB DFU driver (one-time on Windows)**:
   - Open **[Zadig](https://zadig.akeo.ie/)** → **Options → List All Devices** → select **STM32 BOOTLOADER** → choose **WinUSB** → click **Replace/Install Driver**.
   - *(Modern Windows 10/11 includes built-in USB CDC serial drivers — no `pybcdc.inf` needed.)*
4. **Flash with `dfu-util`** (download Windows binaries from https://dfu-util.sourceforge.net/releases/, or use ST's [STM32CubeProgrammer](https://www.st.com/en/development-tools/stm32cubeprogrammer.html) with a `.hex`/`.bin` image):
   ```powershell
   dfu-util --alt 0 -D PYBV10-2026xxxx-v1.29.0.dfu
   ```
5. **Unplug, remove the `BOOT0`–`3V3` jumper, and replug USB.** Verify with:
   ```powershell
   uv run mpremote exec "import sys; print(sys.implementation)"
   ```

---

## Deployment & Storage Architecture (`/flash` vs `/sd`)

All device code lives in `src/` and deploys to **internal flash (`/flash`)** so bumpy rover movement cannot unseat a microSD card mid-run.

* **Internal flash budget:** PYBv1.0 has **~95 KB** usable filesystem space (current `src/` is ~57 KB). Check free space on-device anytime:
  ```powershell
  uv run mpremote exec "import os; s = os.statvfs('/flash'); print(s[0] * s[3], 'bytes free of', s[0] * s[2])"
  ```
* **If the codebase approaches the flash limit** (in order of preference):
  1. Precompile `src/lib/*.py` to `.mpy` bytecode with `mpy-cross` (~50% smaller, faster imports, lower RAM).
  2. Freeze stable drivers into a custom STM32 MicroPython firmware build.
  3. Switch boot to microSD by removing `/flash/SKIPSD` and deploying `src/` to `:/sd/`.
* **Optional microSD for data/SLAM logging:** If you keep an SD card inserted for logs or maps, create an empty `/flash/SKIPSD` file so the Pyboard still boots `/flash/boot.py` → `/flash/main.py`, and mount `/sd` on demand in Python (`os.mount(pyb.SDCard(), "/sd")`).

---

## Development Workflow (`mpremote`)

All common actions are also available as VS Code / Antigravity tasks (`.vscode/tasks.json`).

```powershell
# Live-run local src/ directly over USB serial (no copying files to the board!)
uv run mpremote mount src + exec "import main"

# Open interactive REPL (press Ctrl-] to exit)
uv run mpremote repl

# Mount src/ and drop into an interactive REPL for shakedown testing
uv run mpremote mount src + repl

# Deploy src/ to the Pyboard's internal flash
uv run mpremote fs cp -r src/. :/flash/

# Install MicroPython packages from micropython-lib
uv run mpremote mip install <package>

# Run host-side unit tests (-B avoids creating CPython __pycache__ in src/), lint, and typecheck
uv run python -B -m unittest discover -s tests -v
uv run ruff check src tests
uv run pyright
```

> **Tip:** Avoid editing files over the Pyboard's USB Mass Storage drive (`D:/`) on Windows — concurrent host/MCU caching can corrupt the FAT filesystem. Once you're comfortable with `mpremote`, you can uncomment `pyb.usb_mode("VCP")` in `src/boot.py` for serial-only USB.

---

## Hardware & Pin Map

| Peripheral | Interface | Pyboard Pins |
| --- | --- | --- |
| SparkFun TB6612FNG Dual Motor Driver | GPIO + PWM (20 kHz) | `STBY=X17`, `AIN1=Y6`, `AIN2=Y5`, `PWMA=Y7`, `BIN1=X11`, `BIN2=X12`, `PWMB=Y8` |
| BMP180 Barometer / Temp | I2C Bus 1 (`X`) | `SCL=X9`, `SDA=X10` |
| MPU-9150 9-DOF IMU | I2C Bus 2 (`Y`) | `SCL=Y9`, `SDA=Y10` |
| SRF04 / HC-SR04 Ultrasonic | GPIO | `TRIG=Y3`, `ECHO=Y4` |
| HC-05 Bluetooth Module | UART 2 | `TX=X3` (→ RXD), `RX=X4` (→ TXD) |
| ServoCity SPT50 Pan/Tilt (2× Hitec HS-55) | Servo Headers | `X1` (pan, 2:1 geared), `X2` (tilt, direct) |
| SanDisk 16 GB microSD | Onboard SD Slot | `/sd` (mounted on demand for logs/maps; create `/flash/SKIPSD`) |

*(Unused spare on hand: Feetech FS90R continuous rotation servo.)*

## Wiring Diagram

![Fritzing wiring diagram](diagrams/MicroPython%20Rover%20wiring%20diagram_bb.png)
