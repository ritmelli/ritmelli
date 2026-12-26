"""Throwaway: what the app says of a song whose connection is lost after its header, or
as it opens in the middle, with the pinned ffmpeg.exe."""

import os
import socket
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.ports.ffmpeg.run import decoder
from ritmelli.ports.throwaway_exit_codes_test import ADDRESS, Server, pinned

SONG = Path(__file__).with_name("throwaway_tone.webm").read_bytes()
sent = set[str]()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_: object) -> None:
        pass

    def do_GET(self) -> None:
        how, _, most = self.path.strip("/").partition("-")
        self.close_connection = True
        if how.isdigit():
            return self.send_error(int(how))
        if how == "whole" or self.path not in sent:
            sent.add(self.path)
            asked = self.headers.get("Range", "bytes=0-")[6:]
            at = int(asked.partition("-")[0])
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {at}-{len(SONG) - 1}/{len(SONG)}")
            self.send_header("Content-Length", str(len(SONG) - at))
            self.end_headers()
            self.wfile.write(SONG[at : at + int(most)] if most else SONG[at:])
        if how == "cut":
            self.wfile.flush()
            time.sleep(0.2)
            linger = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
            self.connection.close()
        return None


@pytest.mark.timeout(120)
@pytest.mark.skipif(
    sys.platform != "win32" and "PROOF_FFMPEG" not in os.environ,
    reason="the Windows runner",
)
def test_a_connection_lost_midway(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    given = os.environ.get("PROOF_FFMPEG")
    ffmpeg = Path(given) if given else pinned(tmp_path)
    server = Server((ADDRESS, 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = f"http://{ADDRESS}:{server.server_address[1]}"
    cases = [("403", 0.0), ("whole", 0.0), ("whole-", 30.0)]
    cases += [(f"{how}-{most}", 0.0) for how in ("closed", "cut") for most in (300, 500, 520, 800)]
    cases += [(f"{how}-16384", 30.0) for how in ("closed", "cut")]

    def tried(case: tuple[str, float]) -> str:
        path, seconds = case
        deck, end = Deck(48000), time.monotonic() + 12
        deck.switch(1, seconds)
        feeder = Feeder(deck, decoder(ffmpeg), 24000, 24000, {})
        feeder.ask(Feed(1, f"{here}/{path}", seconds, False, False))
        feeder.run(
            lambda: (
                deck.failed is None
                and time.monotonic() < end
                and deck.space() > 24000
            )
        )
        return deck.failed or "it plays"

    with ThreadPoolExecutor(3) as pool:
        said = dict(zip(cases, pool.map(tried, cases), strict=True))
    server.shutdown()
    with capsys.disabled():
        print(f"\nLOST-MIDWAY on {sys.platform}")
        for (path, seconds), text in said.items():
            print(f"LOST-MIDWAY {path:14} at {seconds:4.0f} s  {text}")
