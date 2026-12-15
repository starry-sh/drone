"""Send completed board logs to the host via USB and restart the logger."""

import argparse
import http.client
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from host import UPLOAD_PATH
from send import upload


def export_logs(port, host, http_port):
    remote = [sys.executable, "-m", "mpremote", "connect", port, "resume"]
    listing = subprocess.run(
        [*remote, "exec", "import os; print('LOGS:'); print('\\n'.join(os.listdir('/')))"],
        check=True, stdout=subprocess.PIPE, text=True, timeout=20,
    ).stdout
    try:
        _, separator, entries = listing.partition("LOGS:\n")
        if not separator:
            raise RuntimeError("could not read the file list from the board")
        names = sorted({name for name in entries.splitlines() if UPLOAD_PATH.fullmatch("/v1/logs/" + name)})
        with TemporaryDirectory() as directory:
            for name in names:
                path = Path(directory) / name
                subprocess.run([*remote, "fs", "cp", ":/" + name, str(path)], check=True, timeout=30)
                status = upload(host, http_port, name, path.read_bytes())
                if status not in (200, 201):
                    raise RuntimeError("%s: host rejected segment (HTTP %d)" % (name, status))
                print("%s: %s" % (name, "saved" if status == 201 else "already saved"))
        return len(names)
    finally:
        subprocess.run([*remote, "reset"], check=True, timeout=20)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="Board USB serial port, e.g. COM5")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--http-port", type=int, default=8765)
    args = parser.parse_args()
    try:
        count = export_logs(args.port, args.host, args.http_port)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, http.client.HTTPException) as exc:
        parser.exit(1, "USB export failed: %s\n" % exc)
    print("Accepted: %d; board files were kept." % count)


if __name__ == "__main__":
    main()
