"""Upload a closed CSV from a PC, or test the receiver with synthetic data."""

import argparse
import http.client
from pathlib import Path

from schema import HEADER

DEMO_NAME = "deadbeef-00000001.csv"
DEMO_CSV = (HEADER + "5000,,,,0\n10000,2026-01-01T12:00:00Z,0.000000,0.000000,1\n").encode("ascii")


def upload(host, port, name, data):
    connection = http.client.HTTPConnection(host, port, timeout=10)
    try:
        connection.request("PUT", "/v1/logs/" + name, data, {"Content-Type": "text/csv"})
        response = connection.getresponse()
        response.read()
        return response.status
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--file", type=Path)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        name, data = (DEMO_NAME, DEMO_CSV) if args.demo else (args.file.name, args.file.read_bytes())
        status = upload(args.host, args.port, name, data)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        parser.exit(1, "Upload failed: %s\n" % exc)
    if status not in (200, 201):
        parser.exit(1, "Upload rejected: HTTP %d\n" % status)
    print("%s: %s" % (name, "saved" if status == 201 else "already saved"))


if __name__ == "__main__":
    main()
