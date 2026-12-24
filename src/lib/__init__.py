"""Rover hardware drivers and abstractions.

Naming convention:
- IC / hardware-specific drivers are named after the part:
  `tb6612fng.py` (`TB6612FNG`), `bmp180.py` (`BMP180`), `mpu9150.py` (`MPU9150`).
- Hardware-agnostic abstractions and assemblies are named after their role:
  `drive.py` (`DifferentialDrive`), `ultrasonic.py` (`Ultrasonic`),
  `servo.py` (`BoundedServo`, `PanTilt`), `serial_link.py` (`SerialLink`).

All modules take explicit hardware dependencies (`machine.I2C`, `machine.UART`,
pins, or servo IDs) and contain no hardcoded rover pinouts.
"""
