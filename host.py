"""Receive version 1 CSV segments over HTTP on a trusted local network."""

import argparse
import csv
import io
import os
import re
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from schema import COLUMNS

MAX_BYTES = 256 * 1024
UPLOAD_PATH = re.compile(r"/v1/logs/([0-9a-f]{1,64}-[0-9]{8,12}\.csv)")
FORMATTED_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def validate_csv(data):
    reader = csv.reader(io.StringIO(data.decode("ascii"), newline=""), strict=True)
    if next(reader, None) != list(COLUMNS) or not data.endswith(b"\n"):
        raise ValueError("bad header or missing final newline")
    previous = -1
    for row in reader:
        if len(row) != len(COLUMNS):
            raise ValueError("bad field count")
        elapsed, utc, lat, lon, valid = row
        if not elapsed.isdigit() or int(elapsed) <= previous:
            raise ValueError("elapsed_ms must increase")
        previous = int(elapsed)
        if valid == "0" and not (utc or lat or lon):
            continue
        if valid != "1" or not FORMATTED_UTC.fullmatch(utc):
            raise ValueError("inconsistent fix")
        datetime.fromisoformat(utc.replace("Z", "+00:00"))
        if not (-90 <= float(lat) <= 90 and -180 <= float(lon) <= 180):
            raise ValueError("coordinates out of range")
    if previous < 0:
        raise ValueError("empty segment")


class Receiver(HTTPServer):
    def __init__(self, address, output):
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        super().__init__(address, UploadHandler)


class UploadHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def do_PUT(self):
        match = UPLOAD_PATH.fullmatch(self.path)
        if not match:
            self.send_error(404)
            return
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding") or len(lengths) != 1:
            self.send_error(400, "Expected one Content-Length and no Transfer-Encoding")
            return
        size = lengths[0]
        if not size.isascii() or not size.isdigit() or len(size) > 9:
            self.send_error(400, "Invalid Content-Length")
            return
        if not 0 < int(size) <= MAX_BYTES:
            self.send_error(413)
            return
        try:
            data = self.rfile.read(int(size))
        except TimeoutError:
            self.send_error(408)
            return
        if len(data) != int(size):
            self.send_error(400, "Incomplete upload")
            return
        try:
            validate_csv(data)
        except (ValueError, csv.Error):
            self.send_error(422, "Invalid CSV segment")
            return
        target = self.server.output / match[1]
        try:
            if target.exists():
                if target.read_bytes() != data:
                    self.send_error(409, "Segment ID already contains different data")
                    return
                status = 200
            else:
                pending = target.with_suffix(".part")
                with pending.open("wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                pending.replace(target)
                status = 201
        except OSError:
            self.send_error(500, "Could not save segment")
            return
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1", help="Host LAN IP for physical testing; default: loopback")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--output", type=Path, default=Path("received"))
    args = parser.parse_args()
    with Receiver((args.bind, args.port), args.output) as server:
        print("Listening on http://%s:%d; output: %s" % (*server.server_address, args.output), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
