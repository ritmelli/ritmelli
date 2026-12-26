"""Throwaway: the text and the exit code that the app reads when the pinned ffmpeg.exe
opens a stream that does not come."""

import hashlib
import os
import re
import socket
import struct
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from ritmelli.ports.ffmpeg.run import decoder

ADDRESS = "127.0.0.1"
STATUS = (400, 401, 403, 404, 410, 416, 429, 500, 503)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_: object) -> None:
        pass

    def do_GET(self) -> None:
        how = self.path.strip("/")
        self.close_connection = True
        if how.isdigit():
            self.send_response(int(how))
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif how == "resets":
            linger = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
            self.connection.close()
        elif how == "hangs":
            time.sleep(8)
        elif how == "empty":
            self.send_response(200)
            self.send_header("Content-Length", "5000")
            self.end_headers()


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *_: object) -> None:
        pass


def pinned(folder: Path) -> Path:
    build = Path(__file__).parents[3] / "installer/build.ps1"
    pin = re.search(
        r"Url = '([^']+/ffmpeg\.exe)'\s+Sha = '([0-9a-f]{64})'", build.read_text("utf-8")
    )
    assert pin
    target = folder / "ffmpeg.exe"
    for wait in (2, 5, 10, 0):
        try:
            with urllib.request.urlopen(pin[1], timeout=20) as got:
                target.write_bytes(got.read())
            break
        except OSError as error:
            print(f"the download failed: {error}")
            time.sleep(wait)
    assert hashlib.sha256(target.read_bytes()).hexdigest() == pin[2]
    return target


@pytest.mark.timeout(120)
@pytest.mark.skipif(
    sys.platform != "win32" and "PROOF_FFMPEG" not in os.environ,
    reason="the Windows runner",
)
def test_the_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    given = os.environ.get("PROOF_FFMPEG")
    ffmpeg = Path(given) if given else pinned(tmp_path)
    server = Server((ADDRESS, 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = f"http://{ADDRESS}:{server.server_address[1]}"
    with socket.socket() as free:
        free.bind((ADDRESS, 0))
        port = free.getsockname()[1]
    ways = {str(each): f"{here}/{each}" for each in STATUS}
    ways |= {each: f"{here}/{each}" for each in ("closes", "resets", "hangs", "empty")}
    ways |= {
        "refused port": f"http://{ADDRESS}:{port}/a",
        "refused port, https": f"https://{ADDRESS}:{port}/a",
        "no such host": "http://rr1.no-such-host.invalid/a",
        "no such host, https": "https://rr1.no-such-host.invalid/a",
        "no route": "http://240.0.0.1/a",
        "no such file": str(tmp_path / "gone.webm"),
    }

    def opened(url: str) -> tuple[str, float]:
        began = time.monotonic()
        reads = decoder(ffmpeg)(url, 0.0)
        try:
            said = f"no error, {reads.read(48000)!r}"
        except RuntimeError as error:
            said = str(error)
        finally:
            reads.close()
        return said, time.monotonic() - began

    with ThreadPoolExecutor(4) as pool:
        found = dict(zip(ways, pool.map(opened, ways.values()), strict=True))
    server.shutdown()
    ends = dict[str, int | None]()
    with capsys.disabled():
        print(f"\nEXIT-CODES on {sys.platform}")
        for name, (said, seconds) in found.items():
            code = re.fullmatch(r"ffmpeg did not exit with code 0: (-?\d+)", said)
            ends[name] = int(code[1]) & 0xFF if code else None
            whole = hex(int(code[1]) & 0xFFFFFFFF) if code else ""
            line = f"last byte {ends[name]}  {whole}  {seconds:.1f} s  {said}"
            print(f"EXIT-CODES {name:20} {line}")
    refused = {name for name, end in ends.items() if end == 8}
    assert refused == {str(each) for each in STATUS}
