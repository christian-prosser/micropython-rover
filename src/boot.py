# boot.py -- executed on Pyboard reset from internal flash (/flash/boot.py)
#
# Deployment & Storage Architecture (Option A: internal /flash):
# - All rover firmware in `src/` deploys to `/flash/` so bumpy driving cannot
#   unseat a microSD card and crash code execution.
# - Internal flash budget: PYBv1.0 has ~95 KB usable filesystem space
#   (PYBv1.1 has ~112 KB). Check free space on-device anytime via:
#       import os; s = os.statvfs("/flash"); print(s[0] * s[3], "bytes free")
# - If the codebase ever approaches the internal flash limit, escalate in order:
#     1. Precompile `src/lib/*.py` to `.mpy` bytecode using `mpy-cross`
#        (smaller on flash, faster imports, lower RAM usage).
#     2. Freeze stable drivers into a custom STM32 MicroPython firmware build.
#     3. Switch boot to microSD: remove `/flash/SKIPSD` and deploy `src/` to `/sd/`.
# - MicroSD logging: if you insert an SD card for SLAM maps or telemetry logs,
#   create an empty `/flash/SKIPSD` file so Pyboard still boots `/flash/boot.py`
#   and mount `/sd` on demand in Python (`os.mount(pyb.SDCard(), "/sd")`).
#
# Note: Do NOT add `lib` to `sys.path` -- always import drivers explicitly as
# `from lib.<module> import ...` to avoid double-importing modules in RAM.

# Optional: switch to serial-only USB once you deploy exclusively via `mpremote`.
# Disabling USB Mass Storage (MSC) prevents Windows/Pyboard FAT corruption.
# import pyb
# pyb.usb_mode("VCP")
# pyb.main("main.py")
