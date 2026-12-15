import tempfile
import threading
import unittest
from pathlib import Path

from collector import CsvSpool
from gps import NmeaStream, parse_nmea
from host import Receiver
from send import DEMO_CSV, DEMO_NAME, upload

VALID = b"GNRMC,123456.00,A,4807.038,S,01131.000,W,0.0,0.0,151226"
INVALID = b"GNRMC,123459.00,V,,,,,,,151226"


def sentence(body):
    checksum = 0
    for byte in body:
        checksum ^= byte
    return b"$" + body + ("*%02X\r\n" % checksum).encode()


def ticks_diff(now, then):
    return now - then


class GpsTests(unittest.TestCase):
    def test_checksummed_fix_contains_time_and_coordinates_from_same_message(self):
        recognized, fix = parse_nmea(sentence(VALID))
        self.assertTrue(recognized)
        self.assertEqual(fix[0], "2026-12-15T12:34:56Z")
        self.assertAlmostEqual(fix[1], -48.1173)
        self.assertAlmostEqual(fix[2], -11.5166667)

    def test_missing_and_wrong_checksums_are_ignored(self):
        self.assertEqual(parse_nmea(b"$" + VALID), (False, None))
        self.assertEqual(parse_nmea(sentence(VALID).replace(b"4807", b"4707")), (False, None))

    def test_invalid_fixes_and_out_of_range_fields(self):
        for body in (INVALID, VALID.replace(b"4807", b"4899"), VALID.replace(b"151226", b"300226")):
            self.assertEqual(parse_nmea(sentence(body)), (True, None))

    def test_stream_recovers_delimited_message_and_expires_fix(self):
        parser = NmeaStream()
        message = sentence(VALID)
        parser.feed(b"noise$" + b"X" * 200 + message[:8], 100)
        self.assertIsNone(parser.fix)
        parser.feed(message[8:], 105)
        self.assertIsNotNone(parser.current(2605, ticks_diff, 2500))
        self.assertIsNone(parser.current(2606, ticks_diff, 2500))
        parser.feed(message + sentence(INVALID), 2700)
        self.assertIsNone(parser.current(2700, ticks_diff, 2500))


class SpoolTests(unittest.TestCase):
    def test_interrupted_file_is_not_published_or_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            first = CsvSpool(directory, "aabb", rows_per_file=2)
            self.assertIsNone(first.append(5000, None))
            self.assertEqual([p.name for p in Path(directory).iterdir()], ["aabb-00000001.part"])
            resumed = CsvSpool(directory, "aabb", rows_per_file=2)
            resumed.append(5000, None)
            finished = Path(resumed.append(10000, parse_nmea(sentence(VALID))[1]))
            self.assertEqual(finished.name, "aabb-00000002.csv")
            self.assertIn("5000,,,,0", finished.read_text(encoding="ascii"))


class ExchangeTests(unittest.TestCase):
    def test_collector_to_receiver_and_idempotent_retry(self):
        with tempfile.TemporaryDirectory() as output, tempfile.TemporaryDirectory() as logs:
            spool = CsvSpool(logs, "aabb")
            spool.append(5000, None)
            spool.append(10000, parse_nmea(sentence(VALID))[1])
            segment = Path(spool.finish())
            data = segment.read_bytes()
            with Receiver(("127.0.0.1", 0), output) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    address = server.server_address
                    self.assertEqual(upload(*address, segment.name, data), 201)
                    self.assertEqual(upload(*address, segment.name, data), 200)
                    self.assertEqual(upload(*address, segment.name, DEMO_CSV), 409)
                    self.assertEqual(upload(*address, DEMO_NAME, DEMO_CSV[:-1]), 422)
                    self.assertEqual(upload(*address, "../escape.csv", DEMO_CSV), 404)
                    self.assertEqual((Path(output) / segment.name).read_bytes(), data)
                    self.assertEqual(len(list(Path(output).iterdir())), 1)
                finally:
                    server.shutdown()
                    thread.join()
