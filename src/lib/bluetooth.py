"""Non-blocking line-oriented UART driver for the HC-05 Bluetooth module.

Pass a pre-constructed `machine.UART` instance (e.g. `machine.UART(2, 9600)` on
Pyboard pins TX=X3 -> HC-05 RXD, RX=X4 -> HC-05 TXD).
"""

import asyncio


class BluetoothLink:
    """Line-buffered serial link over UART for teleop commands and telemetry."""

    def __init__(self, uart, max_line_len=256):
        if max_line_len <= 0:
            raise ValueError("max_line_len must be > 0")
        self._uart = uart
        self._max_line_len = max_line_len
        self._rx_buf = bytearray()

    def send_line(self, text):
        """Send a UTF-8 line terminated with '\\n'."""
        payload = text if text.endswith("\n") else text + "\n"
        return self._uart.write(payload.encode("utf-8"))

    def send_telemetry(self, tag, **fields):
        """Format and send a compact `TAG key=val ...` telemetry line."""
        parts = [tag]
        for key in sorted(fields):
            val = fields[key]
            if isinstance(val, float):
                parts.append("{}={:.3f}".format(key, val))
            else:
                parts.append("{}={}".format(key, val))
        return self.send_line(" ".join(parts))

    def poll_line(self):
        """Drain available UART bytes and return one complete line (str) or None.

        Partial chunks are buffered internally until '\\n' arrives. Lines longer
        than `max_line_len` are discarded to bound RAM usage.
        """
        if self._uart.any():
            chunk = self._uart.read()
            if chunk:
                self._rx_buf.extend(chunk)
                if len(self._rx_buf) > self._max_line_len and b"\n" not in self._rx_buf:
                    self._rx_buf[:] = b""
                    return None

        while True:
            nl_idx = self._rx_buf.find(b"\n")
            if nl_idx == -1:
                return None

            raw_line = bytes(self._rx_buf[:nl_idx])
            del self._rx_buf[: nl_idx + 1]

            if nl_idx > self._max_line_len:
                # Discard oversized line and continue checking any queued valid line
                continue

            try:
                return raw_line.decode("utf-8").strip()
            except UnicodeError:
                continue

    async def readline_async(self, poll_ms=10):
        """Cooperatively wait for the next complete UTF-8 line."""
        while True:
            line = self.poll_line()
            if line is not None:
                return line
            await asyncio.sleep_ms(poll_ms)
