# Hardware Verification & Bring-Up TODOs

Checklist of open hardware questions, wiring bugs found in the Fritzing diagram,
bench calibrations, and planned next features once Stage 1 modernization is done.

---

## 1. Board Identification & Firmware Flashing

- [ ] **Confirm PCB silkscreen**: Check whether the physical board says **`PYBv1.0`** (8 MHz crystal) or **`PYBv1.1`** (12 MHz crystal).
  - The Fritzing diagram uses a `PYBv1.0` part; this repo currently assumes `PYBv1.1` for stubs/links.
  - Flash the matching **MicroPython v1.29.0** `.dfu` image (`PYBV10` vs `PYBV11`) — flashing the wrong one causes USB clock mismatch.
- [ ] **Flash MicroPython v1.29.0** via Zadig (WinUSB) + `dfu-util` (or STM32CubeProgrammer). See `README.md`.
- [ ] **Verify REPL & firmware version**:
  ```powershell
  uv run mpremote exec "import sys; print(sys.implementation)"
  ```
- [ ] **Decide on USB mode & microSD logging (`SKIPSD`)**:
  - Firmware deploys from `src/` to internal `/flash/` (~112 KB usable on PYBv1.1; ~95 KB on PYBv1.0; currently **56.9 KB** — see `src/boot.py` for `.mpy` / frozen / `/sd` escalation options).
  - If a microSD card is inserted, Pyboard boots `/sd` instead of `/flash` unless an empty `/flash/SKIPSD` file exists. Either remove the SD card during bring-up or create `/flash/SKIPSD` (`uv run mpremote exec "open('/flash/SKIPSD','w').close()"`).
  - Once `mpremote` is working reliably, consider uncommenting `pyb.usb_mode("VCP")` in `src/boot.py` to disable USB Mass Storage (`D:/`) and prevent Windows/Pyboard FAT corruption.

---

## 2. Critical Wiring Diagram Audit Findings (Check Physically Before Powering On!)

Auditing the Fritzing netlist (`diagrams/MicroPython Rover wiring diagram.fzz`) against `src/config.py` confirmed **all signal pins match 1-to-1**, but uncovered **6 wiring/electrical issues** in the diagram to verify on the physical rover:

- [ ] **CRITICAL — `TB6612FNG.STBY` on `X17` conflicts with onboard `USR` switch**:
  - `X17` (`PB3`) is hardwired to the Pyboard's `USR` button (pulled to GND via 4.7 kΩ when pressed).
  - Using both `TB6612FNG(stby="X17")` (push-pull output) and `pyb.Switch()` (input + IRQ in `src/rover.py`) causes a direct pin conflict.
  - **Fix**: Move `STBY` to a free GPIO (e.g., `X18`, `X19`, `X20`, `Y1`, `Y2`, `Y11`, or `Y12`) and update `MOTOR_STBY` in `src/config.py` (and the Fritzing diagram).
- [ ] **CRITICAL — Missing common `GND` between `TB6612FNG` / LiPo and Pyboard**:
  - In the `.fzz` netlist, `TB6612FNG.GND` has **no connection to Pyboard `GND`**, and the LiPo `-` terminal is not snapped to the ground wire.
  - **Fix**: Confirm physically that LiPo `-`, `TB6612FNG.GND`, and Pyboard `GND` are all tied together.
- [ ] **CRITICAL — `TB6612FNG.VCC` is wired to `VIN` instead of `3V3`**:
  - In the `.fzz` netlist, `TB6612FNG.VCC` connects to Pyboard `VIN` (5V on USB).
  - Per the TB6612FNG datasheet, logic HIGH threshold is `0.7 * VCC` (3.5V at 5V, which exceeds Pyboard's 3.3V GPIO HIGH!), and `VCC` abs-max is 5.5V.
  - **Fix**: Confirm physically (and update diagram) so `TB6612FNG.VCC` connects to Pyboard **`3V3`** (`V_IH = 2.31V`, 100% in spec).
- [ ] **Check SRF04 `MODE` pin (`Y3` short in diagram)**:
  - In the `.fzz` netlist, `Y3` connects to **both** `SRF04.TRIG` and `SRF04.MODE`.
  - **Fix**: Confirm physically that `Y3` connects only to `TRIG` and `MODE` is left unconnected.
- [ ] **Check HC-05 `VCC` voltage rating (`3V3` vs 5V `VIN`)**:
  - Diagram wires `HC-05.VCC` to Pyboard **`3V3`**.
  - Most blue ZS-040 HC-05 breakouts have an onboard 3.3V regulator requiring **3.6V–6V** on `VCC` (while `TXD`/`RXD` remain 3.3V logic). Check the breakout silkscreen and move `VCC` to regulated 5V if required.
- [ ] **Check battery voltage (1S vs 2S LiPo) and untethered `VIN` power rail**:
  - The diagram's LiPo part is named `Turnigy_1000mAh_2S_20C_Lipo` (7.4V) but labeled `3.7V` (1S), and only connects to `TB6612FNG.VM` — Pyboard `VIN`, the two Hitec HS-55 servos, and SRF04 currently only receive power via USB.
  - **Warning**: Hitec HS-55 servos and SRF04 are **5V (4.8V–6.0V max)** devices — never connect a 2S 7.4V LiPo directly to `VIN` with servos/SRF04 attached; use a 5V BEC/buck converter.
  - Test for brown-outs when motors or both servos start; add bulk capacitance (470–1000 µF) across the servo/motor rail if needed.
- [ ] **Verify ultrasonic `ECHO` pin (`Y4`)**:
  - SRF04 `VCC` is 5V (`VIN`), so `ECHO` outputs 5V logic. `Y4` (`PB9`) is 5V-tolerant on STM32F405; confirm it is on `Y4` and never moved to `X5`/`X6`.

---

## 3. Per-Component Shakedown & Calibration (`src/config.py`)

Run these live without copying files via:
```powershell
uv run mpremote mount src + repl
```
Then inside the REPL, `import shakedown` and run each check one at a time, updating `src/config.py` with the measured values:

### Motors (`TB6612FNG` — `src/lib/tb6612fng.py` & `src/lib/drive.py`)
- [ ] **Verify `machine.PWM` on `Y7` / `Y8` at 20 kHz**: Run `shakedown.test_motors()` with wheels lifted off the desk! Confirm both motors spin smoothly without audible whine.
- [ ] **Confirm left vs. right mapping**: Is `motor_a` the left wheel or right wheel? Toggle `MOTOR_SWAP_SIDES` in `src/config.py` if swapped.
- [ ] **Confirm forward polarity**: With `drive(0.5, 0.5)` (positive speed), do both wheels spin *forward*? Toggle `MOTOR_A_INVERT` / `MOTOR_B_INVERT` in `src/config.py` as needed.
- [ ] **Measure motor stall deadband**: Find the lowest normalized duty (`0.0..1.0`) where each wheel reliably starts turning on the floor under battery power (often `0.25`–`0.35`). Record `MOTOR_MIN_DUTY` in `src/config.py`.
- [ ] **Check straight-line trim**: Do both wheels run at the same speed at equal duty? If the rover drifts left/right, record `MOTOR_LEFT_TRIM` / `MOTOR_RIGHT_TRIM` in `src/config.py`.

### I2C Buses (`BMP180` + `MPU-9150`)
- [ ] **Scan both I2C buses**: Run `shakedown.scan_i2c()`.
  - Expected on Bus 1 (`X`: `X9`/`X10`): **`0x77`** (BMP180, SparkFun SEN-11824).
  - Expected on Bus 2 (`Y`: `Y9`/`Y10`): **`0x68`** (MPU-9150, SparkFun SEN-11486; `0x69` if AD0 pulled high) and **`0x0C`** (AK8975 magnetometer once passthrough is enabled).
- [ ] **Verify `BMP180`**: Run `shakedown.test_bmp180()`. Confirm chip ID `0x55`, plausible room temperature (°C), and local barometric pressure (~98,000–103,000 Pa).
- [ ] **Verify `MPU-9150`**: Run `shakedown.test_mpu9150()`.
  - Confirm `chip_id == 0x68` (or `0x71` if MPU-9250).
  - Confirm gravity reads ~`±1.0 g` on `z` when resting flat.
  - Note which physical IMU axes correspond to rover **forward**, **left**, and **up** (crucial for yaw/heading integration later).
  - Check stationary gyro bias (zero-rate offset) and whether motor currents trigger AK8975 `HOFL` overflow or distort magnetometer readings.

### Ultrasonic (`SRF04` / `HC-SR04` — `Y3`/`Y4`)
- [ ] **Verify distance readings**: Run `shakedown.test_ultrasonic()` aimed at a flat target at known distances (e.g., 20 cm, 50 cm, 100 cm).
- [ ] **Check sensor mounting**: Is the ultrasonic mounted on the pan/tilt servos? Record the height/offset from the rover center once known.

### Servos (`X1`, `X2` — Hitec HS-55)
- [ ] **Determine safe mechanical limits**: Run `shakedown.test_servos()` carefully with narrow angles first (`-20°` to `+20°`), then expand to find safe `min_angle`, `max_angle`, and `center_angle` for `Servo(1)` and `Servo(2)` without binding the mount.
- [ ] **Record servo assignment**: Confirm which is pan (`X1` vs `X2`) and which is tilt, and update `src/config.py`.

### Bluetooth (`HC-05` — UART 2 `X3`/`X4`)
- [ ] **Verify baud rate & pairing**: Confirm default HC-05 data-mode baud rate (usually `9600`, sometimes `38400` or `115200`) and PIN (`1234` or `0000`).
- [ ] **Test bidirectional serial**: Run `shakedown.test_bluetooth()` and send/receive lines from a Windows Bluetooth COM terminal.

---

## 4. Planned Next Features (Post-Modernization Roadmap)

1. **Async Bluetooth Teleop, Deadman Safety & Telemetry (`feat/teleop-and-telemetry`)**:
   - Line-based command protocol over `SerialLink`: `DRIVE <throttle> <turn>`, `TANK <l> <r>`, `STOP`, `BRAKE`, `STANDBY`, `LOOK <pan> <tilt>`, `SCAN`, `TELEM <on|off>`, `PING`.
   - `asyncio` **deadman safety timeout** (~500 ms) so motors auto-stop if the Bluetooth link drops mid-drive.
   - Optional front ultrasonic obstacle stop guard.
   - Periodic `IMU` / `SONAR` / `BARO` / `DRIVE` telemetry stream for logging and PC visualization.
2. **IMU Orientation / Heading Estimator (`feat/orientation-filter`)**:
   - Lightweight complementary filter (`src/lib/orientation.py`) fusing gyro + accel (+ optional tilt-compensated mag) to track rover yaw/heading and detect tilt/stall.
3. **Host-Side PC Companion Tool (`tools/`)**:
   - Windows Python script (outside `src/`, zero `/flash` cost) connecting over Bluetooth COM port for keyboard teleop, telemetry recording, and live sonar-sweep / map plotting.
4. **Exploration & SLAM (`feat/exploration`)**:
   - **Odometry decision**: Current hardware has DC motors without wheel encoders. Decide whether to start with reactive exploration + servo-swept ultrasonic + IMU heading (coarse occupancy map), or add wheel encoders / a VL53L1X ToF sensor for accurate metric SLAM.
   - **Compute split**: Pyboard STM32F405 (192 KB RAM) handles real-time control, sensor fusion, and local obstacle avoidance, while streaming scans/pose over Bluetooth to Windows for full SLAM/visualization.
