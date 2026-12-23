"""Interactive per-component hardware shakedown utilities.

Import from REPL without triggering any hardware side effects:
    uv run mpremote mount src + repl
    >>> import shakedown
    >>> shakedown.scan_i2c()
    >>> shakedown.test_motors()
"""

import time

import config
from rover import Rover

_KNOWN_I2C_DEVICES = {
    0x0C: "AK8975 Magnetometer (MPU-9150)",
    0x68: "MPU-9150 IMU (AD0=LOW)",
    0x69: "MPU-9150 IMU (AD0=HIGH)",
    0x77: "BMP180 Barometer",
}


def scan_i2c(rover=None):
    """Scan I2C bus 1 (X: X9/X10) and bus 2 (Y: Y9/Y10) and report devices."""
    r = rover if rover is not None else Rover()
    results = {}
    for bus_id, label, i2c in (
        (config.I2C_BMP180_BUS, "X (X9/X10)", r.i2c_baro),
        (config.I2C_IMU_BUS, "Y (Y9/Y10)", r.i2c_imu),
    ):
        addrs = i2c.scan()
        results[bus_id] = addrs
        print("I2C bus {} [{}]: {}".format(bus_id, label, [hex(a) for a in addrs]))
        for addr in addrs:
            desc = _KNOWN_I2C_DEVICES.get(addr, "Unknown device")
            print("  0x{:02x} -> {}".format(addr, desc))
    return results


def test_leds(cycles=3, delay_ms=60, rover=None):
    """Chase onboard Pyboard LEDs 1..4."""
    r = rover if rover is not None else Rover()
    try:
        for _ in range(cycles):
            for led in r.leds:
                led.on()
                time.sleep_ms(delay_ms)
                led.off()
            for led in reversed(r.leds):
                led.on()
                time.sleep_ms(delay_ms)
                led.off()
    finally:
        r.all_leds_off()


def test_motors(speed=0.5, duration_ms=1000, rover=None):
    """Exercise Motor A, Motor B, and both together. Lift wheels off desk first!

    `speed` is normalized in (0.0, 1.0].
    """
    print("Motor shakedown at {:.0f}% duty (lift rover wheels off surface!)".format(speed * 100))
    r = rover if rover is not None else Rover()
    with r.motors as driver:
        for label, channels, spd in (
            ("Motor A CW (+)", (driver.motor_a,), speed),
            ("Motor A CCW (-)", (driver.motor_a,), -speed),
            ("Motor B CW (+)", (driver.motor_b,), speed),
            ("Motor B CCW (-)", (driver.motor_b,), -speed),
            ("Both CW (+)", (driver.motor_a, driver.motor_b), speed),
        ):
            print("  Running:", label)
            for ch in channels:
                ch.set_speed(spd)
            time.sleep_ms(duration_ms)
            for ch in channels:
                ch.brake()
            time.sleep_ms(50)
            for ch in channels:
                ch.coast()
            time.sleep_ms(300)
    print("Motors in standby.")


def test_ultrasonic(count=10, samples=3, rover=None):
    """Take `count` median-filtered distance readings from SRF04/HC-SR04."""
    r = rover if rover is not None else Rover()
    sonar = r.sonar
    for i in range(count):
        cm = sonar.distance_cm(samples=samples)
        if cm is None:
            print("[{}] timeout / out of range".format(i + 1))
        else:
            print("[{}] {:.1f} cm".format(i + 1, cm))


def test_bmp180(count=5, delay_ms=500, rover=None):
    """Read chip ID, temperature, pressure, and estimated altitude from BMP180."""
    r = rover if rover is not None else Rover()
    bmp = r.baro
    print("BMP180 chip_id=0x{:02x}".format(bmp.chip_id))
    for i in range(count):
        temp_c, pressure_pa = bmp.read()
        alt_m = bmp.altitude_from_pressure(pressure_pa)
        print(
            "[{}] temp={:.2f} C  pressure={:.1f} Pa  alt={:.1f} m".format(
                i + 1, temp_c, pressure_pa, alt_m
            )
        )
        time.sleep_ms(delay_ms)


def test_mpu9150(count=10, delay_ms=250, calibrate=True, rover=None):
    """Read MPU-9150 accel, gyro, temperature, and AK8975 magnetometer."""
    r = rover if rover is not None else Rover()
    imu = r.imu
    print("MPU-9150 chip_id=0x{:02x}, mag_corr={}".format(imu.chip_id, imu.mag_correction))
    if calibrate:
        print("Keep rover still: calibrating gyro bias...")
        bias = imu.calibrate_gyro(samples=50, delay_ms=5)
        print("Gyro bias (deg/s): ({:.2f}, {:.2f}, {:.2f})".format(*bias))

    for i in range(count):
        ax, ay, az, temp_c, gx, gy, gz = imu.read_imu()
        try:
            mx, my, mz = imu.get_mag()
            mag_str = "mag=({:.1f}, {:.1f}, {:.1f}) uT".format(mx, my, mz)
        except OSError as exc:
            mag_str = "mag=ERR({})".format(exc)
        print(
            "[{}] acc=({:.2f},{:.2f},{:.2f})g  gyr=({:.1f},{:.1f},{:.1f})dps  T={:.1f}C  {}".format(
                i + 1, ax, ay, az, gx, gy, gz, temp_c, mag_str
            )
        )
        time.sleep_ms(delay_ms)


def test_servos(span_deg=20, step_deg=10, rover=None):
    """Gently sweep pan and tilt servos within a conservative +/- `span_deg` window."""
    r = rover if rover is not None else Rover()
    mount = r.mount
    try:
        mount.center()
        time.sleep_ms(300)

        print("Sweeping pan servo +/-{} deg...".format(span_deg))
        for deg in mount.pan.sweep_angles(-span_deg, span_deg, step_deg=step_deg):
            mount.pan.angle(deg)
            time.sleep_ms(250)
            print("  pan={} deg".format(deg))
        mount.pan.center()
        time.sleep_ms(300)

        print("Sweeping tilt servo +/-{} deg...".format(span_deg))
        for deg in mount.tilt.sweep_angles(-span_deg, span_deg, step_deg=step_deg):
            mount.tilt.angle(deg)
            time.sleep_ms(250)
            print("  tilt={} deg".format(deg))
        mount.center()
        time.sleep_ms(300)
    finally:
        mount.release()
    print("Servos centered and released.")


def test_bluetooth(duration_s=15, rover=None):
    """Send a greeting over HC-05 UART and echo back incoming lines for `duration_s`."""
    r = rover if rover is not None else Rover()
    bt = r.bt
    bt.send_line("ROVER READY")
    print(
        "HC-05 UART {} at {} baud: echoing lines for {}s (Ctrl-C to stop)...".format(
            config.BT_UART_ID, config.BT_BAUDRATE, duration_s
        )
    )
    rx_count = 0
    deadline = time.ticks_add(time.ticks_ms(), duration_s * 1000)
    try:
        while time.ticks_diff(deadline, time.ticks_ms()) > 0:
            line = bt.poll_line()
            if line is not None:
                rx_count += 1
                print("  RX:", line)
                bt.send_line("ECHO: " + line)
            time.sleep_ms(20)
    except KeyboardInterrupt:
        pass
    print("Bluetooth echo test complete ({} line(s) received).".format(rx_count))
    return rx_count
