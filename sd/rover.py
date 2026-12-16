import time

import micropython
import pyb

from lib.motor_driver import MOTOR_A, MOTOR_AB, MOTOR_B, DualMotorDriver

leds = [pyb.LED(i) for i in range(1, 5)]
driver = DualMotorDriver()
_demo_running = False


def demo_motor():
    driver.set_speed(MOTOR_A, -100)
    driver.set_speed(MOTOR_B, 100)
    time.sleep_ms(500)

    driver.set_speed(MOTOR_A, 100)
    driver.set_speed(MOTOR_B, -100)
    time.sleep_ms(500)

    driver.set_speed(MOTOR_AB, -100)
    time.sleep_ms(2000)

    driver.set_speed(MOTOR_A, -100)
    driver.set_speed(MOTOR_B, -65)
    time.sleep_ms(2000)

    driver.set_speed(MOTOR_A, -65)
    driver.set_speed(MOTOR_B, -100)
    time.sleep_ms(2000)

    driver.stop(MOTOR_AB, brake_for_ms=50)
    driver.standby()


def all_leds_off():
    for led in leds:
        led.off()


def demo_leds():
    for _ in range(3):
        for led in leds:
            led.toggle()
            time.sleep_ms(50)
            led.toggle()
        for led in reversed(leds):
            led.toggle()
            time.sleep_ms(50)
            led.toggle()
    all_leds_off()


def demo():
    global _demo_running
    if _demo_running:
        return
    _demo_running = True
    try:
        demo_leds()
        demo_motor()
    finally:
        _demo_running = False


def _run_demo_scheduled(_arg):
    demo()


def _on_usr_switch():
    # Switch callbacks execute in hard-IRQ context; defer work via micropython.schedule
    # so demo() can safely allocate and sleep outside the interrupt handler.
    if not _demo_running:
        try:
            micropython.schedule(_run_demo_scheduled, 0)
        except RuntimeError:
            pass


def main():
    print("rover main")
    demo()
    usr_switch = pyb.Switch()
    usr_switch.callback(_on_usr_switch)
