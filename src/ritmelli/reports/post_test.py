import http.server
import ssl
import threading
import urllib.request
from typing import ClassVar, NoReturn

import pytest

from ritmelli.reports import post
from ritmelli.reports.post import Answer, Server

ENVELOPE = b'{"event_id": "9c"}\n{"type": "event"}\n{"release": "\xc3\xa9"}\n'


class Answering(http.server.BaseHTTPRequestHandler):
    reply: ClassVar[bytes] = b""
    received: ClassVar[list[tuple[str, str, str, bytes]]] = []

    def do_POST(self) -> None:
        kind, auth = self.headers["Content-Type"], self.headers["X-Sentry-Auth"]
        body = self.rfile.read(int(self.headers["Content-Length"]))
        Answering.received.append((self.path, kind, auth, body))
        self.wfile.write(Answering.reply)


LOCAL = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answering)
threading.Thread(target=LOCAL.serve_forever, daemon=True).start()
DSN = f"http://0123abcd@127.0.0.1:{LOCAL.server_address[1]}/4512"


def answered(reply: bytes) -> Answer:
    Answering.reply = reply
    return Server(DSN).post(ENVELOPE)


def test_an_envelope_reaches_the_project_of_the_dsn_whole_and_with_its_key() -> None:
    assert answered(b"HTTP/1.1 200 OK\r\n\r\n") == Answer(200, 0.0)
    assert Answering.received[-1] == (
        "/api/4512/envelope/",
        "application/x-sentry-envelope",
        "Sentry sentry_version=7, sentry_key=0123abcd, sentry_client=ritmelli",
        ENVELOPE,
    )


def test_the_longest_wait_the_server_asks_for_comes_with_any_status() -> None:
    refused = b"HTTP/1.1 429 Too Many Requests\r\nRetry-After: 60"
    limits = b"\r\nX-Sentry-Rate-Limits: 30:error:key"
    date = b"\r\nRetry-After: Wed, 21 Oct 2026 07:28:00 GMT"
    replies = {
        refused: Answer(429, 60.0),
        refused + limits + b",90:default:key": Answer(429, 90.0),
        b"HTTP/1.1 200 OK" + limits + b", 2700:session:key": Answer(200, 2700.0),
        b"HTTP/1.1 503 Service Unavailable" + date: Answer(503, 0.0),
    }
    for reply, answer in replies.items():
        assert answered(reply + b"\r\n\r\n") == answer, reply


def test_a_reply_cut_in_its_status_line_gives_no_status() -> None:
    assert answered(b"HTTP/1.1 2") == Answer(None, 0.0)


def test_a_server_that_hangs_gives_no_status_and_https_takes_the_roots_of_the_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roots = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    asked: list[tuple[str, float, ssl.SSLContext]] = []

    def hung(
        request: urllib.request.Request, *, timeout: float, context: ssl.SSLContext
    ) -> NoReturn:
        asked.append((request.full_url, timeout, context))
        raise TimeoutError

    monkeypatch.setattr(post, "tls", lambda: roots)
    monkeypatch.setattr(urllib.request, "urlopen", hung)
    assert Server("https://0123abcd@example.com/4512").post(ENVELOPE) == (None, 0.0)
    address = "https://example.com/api/4512/envelope/"
    assert asked == [(address, post.TIMEOUT, roots)]
