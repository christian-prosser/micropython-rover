# Rover TODOs & Roadmap

Checklist of hardware bring-up items, wiring diagram bugs to verify on the bench,
per-component calibrations, and planned software features toward exploration / SLAM.

---

## 1. Board Identification & Firmware Flashing

- [x] **Confirm PCB silkscreen**: Confirmed **`PYBv1.0`** (8 MHz HSE crystal, MCP1802 LDO max **10V** on `V+`/`VIN`, no underside JST battery pads, `BOOT0` pin for DFU).
- [ ] **Flash MicroPython v1.29.0 (`PYBV10-*.dfu`)** from https://micropython.org/download/PYBV10/ via Zadig (WinUSB) + `dfu-util` (or STM32CubeProgrammer). Jumper **`BOOT0` → `3V3`** for hardware DFU mode. See `README.md`.
- [ ] **Verify REPL & firmware version**:
  ```powershell
  uv run mpremote exec "import sys; print(sys.implementation)"
  ```
- [ ] **Configure `SKIPSD` for the SanDisk 16 GB microSD & USB mode**:
  - Firmware deploys from `src/` to internal `/flash/` (~95 KB usable on PYBv1.0; currently **57.1 KB** — see `src/boot.py` for `.mpy` / frozen / `/sd` escalation options).
  - Because a **SanDisk 16 GB microSD** card is installed, the Pyboard will automatically boot `/sd` instead of `/flash` unless you create an empty `/flash/SKIPSD` file (`uv run mpremote exec "open('/flash/SKIPSD','w').close()"` — or pop the card out during initial bring-up). Once `SKIPSD` is in place, you can mount the 16 GB card on demand (`os.mount(pyb.SDCard(), "/sd")`) for SLAM maps and telemetry logs.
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
- [ ] **Check battery voltage (1S vs 2S LiPo), FA-130 motor limits, and untethered `VIN` power rail**:
  - The diagram's LiPo part is named `Turnigy_1000mAh_2S_20C_Lipo` (7.4V) but labeled `3.7V` (1S), and only connects to `TB6612FNG.VM` — Pyboard `VIN`, the two Hitec HS-55 servos, and SRF04 currently only receive power via USB.
  - **Tamiya 70097 FA-130 motors** are rated **1.5V–3.0V** (~150 mA no-load, **~2.1 A stall at 3V** — above TB6612FNG's 1.2 A continuous rating, within its 3.2 A peak). A **1S 3.7V LiPo** is appropriate for stock FA-130s; running a 2S 7.4V LiPo at full duty will overheat/burn out stock 3V brushes.
  - **Brush noise suppression**: Confirm whether **0.1 µF ceramic capacitors** are soldered across each FA-130 motor's terminals (Tamiya 130 brushed motors generate heavy EMI that can glitch I2C or reset the Pyboard).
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

### Motors & Tracked Drivetrain (Tamiya 70229 32 mm Track Set + 70097 Twin-Motor Gearbox — `src/lib/tb6612fng.py` & `src/lib/drive.py`)
- [ ] **Note assembled gear ratio**: Check whether the Tamiya 70097 gearbox is built in **58.2:1** (high-speed) or **203.7:1** (high-torque) configuration.
- [ ] **Verify `machine.PWM` on `Y7` / `Y8` at 20 kHz**: Run `shakedown.test_motors()` with tracks lifted off the desk! Confirm both tracks run smoothly without audible whine.
- [ ] **Confirm left vs. right mapping**: Is `motor_a` the left track or right track? Toggle `MOTOR_SWAP_SIDES` in `src/config.py` if swapped.
- [ ] **Confirm forward polarity**: Because the Tamiya 70097 mounts both FA-130 motors mirrored, one side will likely need `MOTOR_A_INVERT = True` or `MOTOR_B_INVERT = True` in `src/config.py` so `drive(0.5, 0.5)` drives both tracks forward.
- [ ] **Measure track stall deadband**: Find the lowest normalized duty (`0.0..1.0`) where each track reliably starts moving on the floor under battery power (often `0.25`–`0.35`). Record `MOTOR_MIN_DUTY` in `src/config.py`.
- [ ] **Check straight-line trim**: Do both tracks run at the same speed at equal duty? If the rover drifts left/right, record `MOTOR_LEFT_TRIM` / `MOTOR_RIGHT_TRIM` in `src/config.py`.
- [ ] **Avoid prolonged stalls**: Stock FA-130 stall current (~2.1 A at 3V) exceeds TB6612FNG's 1.2 A continuous rating — plan to add soft-start / slew-rate ramping in Stage 2 (`feat/teleop-and-telemetry`).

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

### Servos (ServoCity SPT50 Pan/Tilt + 2× Hitec HS-55 on `X1`, `X2`)
- [ ] **Account for the SPT50 2:1 pan gear ratio**: The SPT50 pan axis is geared **2:1** (`±45°` servo ≈ `±90°` turret, 180°+ total sweep), while tilt is direct-drive (~90° range). Keep initial servo limits conservative (`SERVO_PAN_MIN/MAX = -45/+45`) so ultrasonic/tilt cables can't twist or snag.
- [ ] **Determine safe mechanical limits**: Run `shakedown.test_servos()` carefully with narrow angles first (`-20°` to `+20°` servo = `±40°` pan turret!), then expand to find safe `min_angle`, `max_angle`, and `center_angle` for `Servo(1)` and `Servo(2)` without binding the mount or pulling wires.
- [ ] **Verify true turret angle vs. servo angle**: Record actual `SERVO_PAN_GEAR_RATIO` (nominally `2.0`) and center offset in `src/config.py` — critical so future sonar sweeps plot obstacles at the true bearing!
- [ ] **Record servo assignment**: Confirm which header is pan (`X1` vs `X2`) and which is tilt, and update `src/config.py`.
- *(Note: unused **Feetech FS90R** continuous rotation servo on hand if needed later — controlled via `pyb.Servo.speed(-100..100)`, not `angle()`.)*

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
   - **Chassis upgrade (planned)**: Current chassis uses Tamiya 70098 Universal Plate (160×60 mm) + 70143 Universal Arm Set — workable for initial shakedown, but cramped, flexible under track tension, and transmits motor vibration to the IMU. Replace with a cleaner, stiffer chassis later (e.g., custom 3D-printed / laser-cut multi-deck frame with proper standoffs, cable routing, isolated IMU/magnetometer mounting away from motor currents, or a rigid chassis kit with integrated wheel encoders).
   - **Skid-steer odometry reality**: Tracked vehicles deliberately slip laterally when turning, so even with track/sprocket encoders, turn odometry drifts — rely on the **MPU-9150 gyro** as the primary heading source during turns.
   - **Sensor/hardware upgrades to consider later**: Drop-in 6V low-current 130 motors (e.g., Pololu) if stall current trips TB6612FNG, optical/Hall sprocket encoders for forward distance, or a VL53L1X ToF laser ranger for cleaner distance scans than ultrasonic.
   - **Compute split**: Pyboard STM32F405 (192 KB RAM) handles real-time control, sensor fusion, and local obstacle avoidance, while streaming scans/pose over Bluetooth to Windows for full SLAM/visualization.
