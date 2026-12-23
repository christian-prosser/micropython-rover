# Hardware Verification & Bring-Up TODOs

Checklist of open hardware questions, wiring checks, and calibrations to verify once the physical Pyboard rover is on your bench.

---

## 1. Board Identification & Firmware Flashing

- [ ] **Confirm PCB silkscreen**: Check whether the physical board says **`PYBv1.0`** (8 MHz crystal) or **`PYBv1.1`** (12 MHz crystal).
  - The Fritzing diagram shows `PYBv1.0`; this repo currently assumes `PYBv1.1` for stubs/links.
  - Flash the matching **MicroPython v1.29.0** `.dfu` image (`PYBV10` vs `PYBV11`) — flashing the wrong one causes USB clock mismatch.
- [ ] **Flash MicroPython v1.29.0** via Zadig (WinUSB) + `dfu-util` (or STM32CubeProgrammer). See `README.md`.
- [ ] **Verify REPL & firmware version**:
  ```powershell
  uv run mpremote exec "import sys; print(sys.implementation)"
  ```
- [ ] **Decide on USB mode & microSD logging (`SKIPSD`)**:
  - Firmware deploys from `src/` to internal `/flash/` (~112 KB usable on PYBv1.1; ~95 KB on PYBv1.0 — see `src/boot.py` for `.mpy` / frozen / `/sd` escalation options if we ever approach that limit).
  - If a microSD card is inserted on the board, Pyboard boots `/sd` instead of `/flash` unless an empty `/flash/SKIPSD` file exists! Either remove the SD card during bring-up or create `/flash/SKIPSD` (`uv run mpremote exec "open('/flash/SKIPSD','w').close()"`).
  - Once `mpremote` is working reliably, consider uncommenting `pyb.usb_mode("VCP")` in `src/boot.py` to disable USB Mass Storage (`D:/`) and prevent Windows/Pyboard FAT corruption.

---

## 2. Power & Wiring Safety Checks (Before Running Motors/Servos)

- [ ] **Check HC-05 `VCC` voltage rating**:
  - The wiring diagram connects HC-05 `VCC` to Pyboard **`3V3`**.
  - Most blue ZS-040 HC-05 breakouts have an onboard 3.3V regulator and require **3.6V–6V** on `VCC` (while `TXD`/`RXD` remain 3.3V logic). Check the silkscreen on the back of your HC-05 breakout (`3.6V-6V` vs bare `3.3V`) and move `VCC` to `VIN` if it has a regulator.
- [ ] **Check power distribution & brown-out behavior**:
  - Diagram shows the 3.7V LiPo powering TB6612FNG `VM`, while `VIN` powers the servos and SRF04 ultrasonic sensor.
  - Confirm how the Pyboard itself is powered when untethered from USB (e.g., separate battery/boost converter on `VIN`, or LiPo).
  - Test whether starting motors or sweeping both servos causes the Pyboard to reset (brown-out). Add bulk capacitance (e.g., 470µF–1000µF across servo/motor rails) if needed.
- [ ] **Verify ultrasonic `ECHO` pin (`Y4`)**:
  - SRF04 `VCC` is 5V (`VIN`), so `ECHO` outputs 5V logic.
  - `Y4` (`PB9`) on STM32F405 is 5V-tolerant (FT) in digital input mode — confirm physically that `ECHO` is wired to `Y4` and **not** `X5`/`X6` (`PA4`/`PA5`, which are NOT 5V-tolerant).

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
- [ ] **Measure motor stall deadband**: Find the lowest normalized duty (`0.0..1.0`) where each wheel reliably starts turning on the floor under battery power (often `0.25`–`0.35` on 3.7V LiPo). Record `MOTOR_MIN_DUTY` in `src/config.py`.
- [ ] **Check straight-line trim**: Do both wheels run at the same speed at equal duty? If the rover drifts left/right, record `MOTOR_LEFT_TRIM` / `MOTOR_RIGHT_TRIM` in `src/config.py`.

### I2C Buses (`BMP180` + `MPU-9150`)
- [ ] **Scan both I2C buses**: Run `shakedown.scan_i2c()`.
  - Expected on Bus 1 (`X`: `X9`/`X10`): **`0x77`** (BMP180).
  - Expected on Bus 2 (`Y`: `Y9`/`Y10`): **`0x68`** (MPU-9150; `0x69` if AD0 pulled high) and **`0x0C`** (AK8975 magnetometer once passthrough is enabled).
- [ ] **Verify `BMP180`**: Run `shakedown.test_bmp180()`. Confirm chip ID `0x55`, plausible room temperature (°C), and local barometric pressure (~98,000–103,000 Pa).
- [ ] **Verify `MPU-9150`**: Run `shakedown.test_mpu9150()`.
  - Confirm `chip_id == 0x68` (or `0x71` if it's actually an MPU-9250).
  - Confirm gravity reads ~`±1.0 g` on `z` when resting flat.
  - Note which physical IMU axes correspond to rover **forward**, **left**, and **up** (crucial for yaw/heading integration later!).
  - Check stationary gyro bias (zero-rate offset) and whether motor currents distort the magnetometer readings (hard/soft-iron interference near DC motors!).

### Ultrasonic (`SRF04` / `HC-SR04` — `Y3`/`Y4`)
- [ ] **Verify distance readings**: Run `shakedown.test_ultrasonic()` aimed at a flat target at known distances (e.g., 20 cm, 50 cm, 100 cm).
- [ ] **Check sensor mounting**: Is the ultrasonic mounted on the pan/tilt servos? Record the height/offset from the rover center once known.

### Servos (`X1`, `X2`)
- [ ] **Determine safe mechanical limits**: Run `shakedown.test_servos()` carefully with narrow angles first (`-20°` to `+20°`), then expand to find actual safe `min_angle`, `max_angle`, and `center_angle` for `Servo(1)` (pan) and `Servo(2)` (tilt) without binding the mount!
- [ ] **Record servo assignment**: Confirm which is pan (`X1` vs `X2`) and which is tilt, and update `src/config.py`.

### Bluetooth (`HC-05` — UART 2 `X3`/`X4`)
- [ ] **Verify baud rate & pairing**: Confirm default HC-05 data-mode baud rate (usually `9600`, sometimes `38400` or `115200`) and PIN (`1234` or `0000`).
- [ ] **Test bidirectional serial**: Run `shakedown.test_bluetooth()` and send/receive lines from a Windows Bluetooth COM terminal.

---

## 4. Future Exploration & SLAM Notes (Deferred Until Shakedown Passes)

- [ ] **Odometry decision**: Current hardware has DC motors without wheel encoders. Decide whether to:
  1. Start with reactive exploration + servo-swept ultrasonic + IMU yaw heading (coarse occupancy map), or
  2. Add wheel encoders (optical slot disks / Hall sensors) or a ToF distance sensor (e.g., VL53L1X) for more accurate metric SLAM.
- [ ] **Compute split**: Pyboard STM32F405 has 192 KB RAM — great for real-time control, sensor fusion (complementary/Madgwick filter), and local reactive avoidance, while streaming scans/pose over HC-05 Bluetooth to a Python script on Windows for visualization and full SLAM.
