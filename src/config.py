"""Central hardware configuration and calibration constants for the rover.

All pin assignments match `diagrams/MicroPython Rover wiring diagram_bb.png`.
Items marked TODO should be verified/calibrated during physical bring-up
(see TODO.md).
"""

from micropython import const

# --- TB6612FNG Dual Motor Driver ---
# TODO(hardware): X17 (PB3) is shared with the onboard USR switch (4.7 kOhm pull-down
# when pressed) and conflicts with `pyb.Switch()`. Move STBY to a free GPIO (e.g. X18/Y11).
MOTOR_STBY = "X17"
MOTOR_A_PINS = ("Y6", "Y5", "Y7")  # (AIN1, AIN2, PWMA / TIM12 CH1)
MOTOR_B_PINS = ("X11", "X12", "Y8")  # (BIN1, BIN2, PWMB / TIM12 CH2)

MOTOR_PWM_FREQ = const(20_000)  # 20 kHz (above audible range; TB6612FNG supports up to 100 kHz)

# TODO(hardware): Verify wheel sides, forward polarity, deadband, and straight-line trim.
MOTOR_SWAP_SIDES = False  # False: A=left, B=right; True: B=left, A=right
MOTOR_A_INVERT = False
MOTOR_B_INVERT = False
MOTOR_MIN_DUTY = 0.0  # Normalized [0.0..1.0), e.g. 0.25..0.35 once measured under battery load
MOTOR_LEFT_TRIM = 1.0
MOTOR_RIGHT_TRIM = 1.0

# --- I2C Buses ---
# Bus 1 ('X'): SCL=X9, SDA=X10 -> BMP180 (0x77)
I2C_BMP180_BUS = const(1)
# Bus 2 ('Y'): SCL=Y9, SDA=Y10 -> MPU-9150 (0x68) + AK8975 Mag (0x0C)
I2C_IMU_BUS = const(2)
I2C_FREQ = const(400_000)

# --- SRF04 / HC-SR04 Ultrasonic ---
# Y4 (PB9) is 5V-tolerant on STM32F405; never move ECHO to X5/X6 without a resistor.
ULTRASONIC_TRIG = "Y3"
ULTRASONIC_ECHO = "Y4"
ULTRASONIC_TIMEOUT_US = const(30_000)  # ~5 m max range
ULTRASONIC_COOLDOWN_MS = const(60)  # minimum acoustic echo settling time

# --- ServoCity SPT50 Pan/Tilt with 2x Hitec HS-55 Servos (Pyboard X1, X2) ---
# NOTE: SPT50 pan axis has a 2:1 overdrive gear ratio (e.g. +/-45 deg servo = +/-90 deg turret)
# and tilt is direct-drive (~90 deg range). Keep servo angles conservative to avoid twisting
# ultrasonic/tilt wiring.
# TODO(hardware): Verify which header is pan vs tilt and measure exact mechanical stops.
SERVO_PAN_ID = const(1)  # X1
SERVO_PAN_GEAR_RATIO = 2.0  # turret_deg = servo_deg * SERVO_PAN_GEAR_RATIO
SERVO_PAN_MIN = const(-45)  # servo degrees (~-90 deg turret on 2:1 SPT50)
SERVO_PAN_MAX = const(45)  # servo degrees (~+90 deg turret on 2:1 SPT50)
SERVO_PAN_CENTER = const(0)

SERVO_TILT_ID = const(2)  # X2
SERVO_TILT_MIN = const(-30)
SERVO_TILT_MAX = const(45)
SERVO_TILT_CENTER = const(0)

# --- HC-05 Bluetooth UART ---
# UART 2: TX=X3 (to HC-05 RXD), RX=X4 (to HC-05 TXD)
# TODO(hardware): Verify HC-05 VCC voltage (3V3 vs VIN) and configured baud rate.
BT_UART_ID = const(2)
BT_BAUDRATE = const(9600)
