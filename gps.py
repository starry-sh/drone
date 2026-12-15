"""Minimal checksum-verified NMEA RMC parser for MicroPython and CPython."""


def _digits(raw):
    return bool(raw) and all(48 <= byte <= 57 for byte in raw)


def _decimal_parts(raw):
    dot = raw.find(b".")
    return (raw, None) if dot < 0 else (raw[:dot], raw[dot + 1:])


def _coordinate(raw, hemi, limit, positive, negative):
    width = 2 if limit == 90 else 3
    degrees, minutes = raw[:width], raw[width:]
    whole, decimal = _decimal_parts(minutes)
    if (len(degrees) != width or not _digits(degrees) or len(whole) != 2
            or not _digits(whole) or (decimal is not None and not _digits(decimal))
            or hemi not in (positive, negative)):
        raise ValueError("invalid coordinate")
    degrees, minutes = int(degrees), float(minutes)
    if degrees > limit or minutes >= 60 or (degrees == limit and minutes):
        raise ValueError("coordinate out of range")
    result = degrees + minutes / 60
    return -result if hemi == negative else result


def _timestamp(clock, date):
    whole, decimal = _decimal_parts(clock)
    if (len(whole) != 6 or not _digits(whole) or (decimal is not None and not _digits(decimal))
            or len(date) != 6 or not _digits(date)):
        raise ValueError("invalid date/time")
    hour, minute, second = int(whole[:2]), int(whole[2:4]), int(whole[4:])
    day, month, year = int(date[:2]), int(date[2:4]), 2000 + int(date[4:])
    if month < 1 or month > 12 or hour > 23 or minute > 59 or second > 59:
        raise ValueError("date/time out of range")
    days = (31, 29 if year % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    if day < 1 or day > days[month - 1]:
        raise ValueError("day out of range")
    return "%04d-%02d-%02dT%02d:%02d:%02dZ" % (year, month, day, hour, minute, second)


def parse_nmea(line):
    """Return (is_rmc, fix); a checksummed invalid RMC clears the current fix."""
    line = line.rstrip(b"\r\n")
    if len(line) < 10 or line[:6] not in (b"$GPRMC", b"$GNRMC") or line[6:7] != b",":
        return False, None
    if line[-3:-2] != b"*":
        return False, None
    checksum = 0
    for byte in line[1:-3]:
        checksum ^= byte
    if ("%02X" % checksum).encode() != line[-2:].upper():
        return False, None
    fields = line[1:-3].split(b",")
    if len(fields) < 10 or fields[2] != b"A":
        return True, None
    try:
        return True, (
            _timestamp(fields[1], fields[9]),
            _coordinate(fields[3], fields[4], 90, b"N", b"S"),
            _coordinate(fields[5], fields[6], 180, b"E", b"W"),
        )
    except ValueError:
        return True, None


class NmeaStream:
    def __init__(self):
        self.pending = bytearray()
        self.fix = None
        self.fix_at = None

    def feed(self, data, now_ms):
        for byte in data:
            if byte == 36:
                self.pending = bytearray(b"$")
            elif byte == 10:
                is_rmc, fix = parse_nmea(bytes(self.pending))
                self.pending = bytearray()
                if is_rmc:
                    self.fix = fix
                    self.fix_at = now_ms if fix is not None else None
            elif self.pending:
                if len(self.pending) < 128:
                    self.pending.append(byte)
                else:
                    self.pending = bytearray()

    def current(self, now_ms, ticks_diff, max_age_ms):
        if self.fix_at is not None:
            if 0 <= ticks_diff(now_ms, self.fix_at) <= max_age_ms:
                return self.fix
            self.fix = self.fix_at = None
        return None
