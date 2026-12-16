# boot.py -- run on boot-up
# Keep boot.py minimal so the board always boots cleanly into REPL if main.py fails.

import sys

for _path in ("/sd", "/sd/lib"):
    if _path not in sys.path:
        sys.path.append(_path)

# Optional: switch to serial-only USB once you deploy exclusively via `mpremote`.
# Disabling USB Mass Storage (MSC) avoids Windows/Pyboard FAT filesystem corruption.
# import pyb
# pyb.usb_mode("VCP")
# pyb.main("main.py")
