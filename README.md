# micropython-rover

MicroPython firmware for a Pyboard-based wheeled rover (STM32F405), targeting **MicroPython v1.29.0**.

> **TODO (Hardware Check Before Flashing):** Confirm the silkscreen on your physical Pyboard (`PYBv1.0` vs `PYBv1.1`).
> - **PYBv1.0** uses an 8 MHz crystal → flash `PYBV10-*.dfu`.
> - **PYBv1.1** uses a 12 MHz crystal → flash `PYBV11-*.dfu`.
> - This repo currently assumes **PYBv1.1** for firmware links and type stubs.
> - See [`HARDWARE_TODO.md`](HARDWARE_TODO.md) for the full list of hardware questions, wiring checks, and bring-up calibrations to verify when you have the board.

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

*(If your physical board turns out to be PYBv1.0, the PYBv1.1 stubs share the same STM32F405 pins and APIs.)*

---

### 2. Flash Latest Firmware to the Pyboard (v1.29.0)

1. **Download the latest standard `.dfu` build** for your confirmed board revision:
   - PYBv1.1: https://micropython.org/download/PYBV11/
   - PYBv1.0: https://micropython.org/download/PYBV10/
2. **Enter DFU bootloader mode**:
   - *Via REPL (if currently booting)*: run `import machine; machine.bootloader()`.
   - *Via hardware jumper*: unplug USB, jumper **`DFU` / `BOOT0` (`P1`)** to **`3V3`**, then reconnect USB.
3. **Install WinUSB DFU driver (one-time on Windows)**:
   - Open **[Zadig](https://zadig.akeo.ie/)** → **Options → List All Devices** → select **STM32 BOOTLOADER** → choose **WinUSB** → click **Replace/Install Driver**.
   - *(Modern Windows 10/11 includes built-in USB CDC serial drivers — no `pybcdc.inf` needed.)*
4. **Flash with `dfu-util`** (download Windows binaries from https://dfu-util.sourceforge.net/releases/, or use ST's [STM32CubeProgrammer](https://www.st.com/en/development-tools/stm32cubeprogrammer.html) with a `.hex`/`.bin` image):
   ```powershell
   dfu-util --alt 0 -D PYBV11-2026xxxx-v1.29.0.dfu
   ```
5. **Unplug, remove the `DFU`–`3V3` jumper, and replug USB.** Verify with:
   ```powershell
   uv run mpremote exec "import sys; print(sys.implementation)"
   ```

---

## Development Workflow (`mpremote`)

All common actions are also available as VS Code / Antigravity tasks (`.vscode/tasks.json`).

```powershell
# Live-run local sd/ directly over USB serial (no copying files to the board!)
uv run mpremote mount sd + exec "import main"

# Open interactive REPL (press Ctrl-] to exit)
uv run mpremote repl

# Mount sd/ and drop into an interactive REPL for quick testing
uv run mpremote mount sd + repl

# Deploy files to the board's flash and SD card
uv run mpremote fs cp flash/boot.py :/flash/boot.py
uv run mpremote fs cp -r sd/. :/sd/

# Install MicroPython packages from micropython-lib
uv run mpremote mip install <package>

# Run host-side unit tests, lint, and static typecheck
uv run python -m unittest discover -s tests -v
uv run ruff check flash sd tests
uv run pyright
```

> **Tip:** Avoid editing files over the Pyboard's USB Mass Storage drive (`D:/`) on Windows — concurrent host/MCU caching can corrupt the FAT filesystem. Once you're comfortable with `mpremote`, you can uncomment `pyb.usb_mode('VCP')` in `flash/boot.py` for serial-only USB.

---

## Hardware & Pin Map

| Peripheral | Interface | Pyboard Pins |
| --- | --- | --- |
| SparkFun TB6612FNG Dual Motor Driver | GPIO + TIM12 PWM | `STBY=X17`, `AIN1=Y6`, `AIN2=Y5`, `PWMA=Y7`, `BIN1=X11`, `BIN2=X12`, `PWMB=Y8` |
| BMP180 Barometer / Temp | I2C Bus 1 (`X`) | `SCL=X9`, `SDA=X10` |
| MPU-9150 9-DOF IMU | I2C Bus 2 (`Y`) | `SCL=Y9`, `SDA=Y10` |
| SRF04 / HC-SR04 Ultrasonic | GPIO | `TRIG=Y3`, `ECHO=Y4` |
| HC-05 Bluetooth Module | UART 2 | `TX=X3` (→ RXD), `RX=X4` (→ TXD) |
| Servos 1 & 2 | Servo Headers | `X1`, `X2` |

## Wiring Diagram

![Fritzing wiring diagram](diagrams/MicroPython%20Rover%20wiring%20diagram_bb.png)
