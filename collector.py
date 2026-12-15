"""RP2350B GPS logger. Deploy this module as main.py with gps.py and schema.py."""

import os

from gps import NmeaStream
from schema import HEADER

UART_ID = 1
GPS_RX_PIN = 5
GPS_BAUD = 9600
SAMPLE_MS = 5000
MAX_GPS_AGE_MS = 2500
ROWS_PER_FILE = 12


class CsvSpool:
    """Publish only closed segments; interrupted segments retain .part files."""

    def __init__(self, directory, device_id, rows_per_file=ROWS_PER_FILE):
        self.directory = directory.rstrip("/")
        self.prefix = device_id + "-"
        self.limit = rows_per_file
        self.rows = 0
        self.sequence = 0
        for name in os.listdir(directory):
            if not name.startswith(self.prefix) or not name.endswith((".csv", ".part")):
                continue
            number = name[len(self.prefix):name.rfind(".")]
            if number.isdigit():
                self.sequence = max(self.sequence, int(number))

    def append(self, elapsed_ms, fix):
        if self.rows == 0:
            self.sequence += 1
            self.stem = "%s/%s%08d" % (self.directory, self.prefix, self.sequence)
        text = "%d,,,,0\n" % elapsed_ms if fix is None else (
            "%d,%s,%.6f,%.6f,1\n" % (elapsed_ms, fix[0], fix[1], fix[2])
        )
        with open(self.stem + ".part", "a") as output:
            if self.rows == 0:
                output.write(HEADER)
            output.write(text)
        self.rows += 1
        if self.rows == self.limit:
            return self.finish()
        return None

    def finish(self):
        if self.rows == 0:
            return None
        target = self.stem + ".csv"
        os.rename(self.stem + ".part", target)
        self.rows = 0
        return target


def run():
    from binascii import hexlify
    import time
    from machine import Pin, UART, unique_id

    # Listen only: there is no wiring from RP2350B TX to the GPS receiver.
    uart = UART(UART_ID, baudrate=GPS_BAUD, rx=Pin(GPS_RX_PIN), timeout=0, rxbuf=1024)
    gps = NmeaStream()
    spool = CsvSpool("/", hexlify(unique_id()).decode())
    last_sample = time.ticks_ms()
    elapsed_ms = 0
    try:
        while True:
            now = time.ticks_ms()
            data = uart.read(256)
            if data:
                gps.feed(data, now)
            fix = gps.current(now, time.ticks_diff, MAX_GPS_AGE_MS)
            delta = time.ticks_diff(now, last_sample)
            if delta >= SAMPLE_MS:
                elapsed_ms += delta
                spool.append(elapsed_ms, fix)
                last_sample = now
            time.sleep_ms(10)
    except KeyboardInterrupt:
        spool.finish()


if __name__ == "__main__":
    run()
