import http.server
import ssl
import threading
import urllib.error
import urllib.request
from typing import NoReturn

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.http import run
from ritmelli.ports.http.effects import Get, GetFailed, Got


class Answering(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/drop":
            self.wfile.write(b"HTTP/1.1 2")
        else:
            self.send_response(204 if self.path == "/ok" else 403)
            self.end_headers()


SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answering)
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{SERVER.server_address[1]}"


def answers(url: str) -> tuple[Get, list[Event]]:
    sent = Get(url)
    events: list[Event] = []
    run.get(sent, events.append)
    return sent, events


def test_an_answer_gives_its_status_and_an_error_status_is_an_answer_too() -> None:
    for path, status in (("/ok", 204), ("/forbidden", 403)):
        sent, events = answers(f"{BASE}{path}")
        assert events == [Got(sent, status)]


def test_a_reply_cut_in_its_status_line_fails_with_what_the_server_sent() -> None:
    sent, events = answers(f"{BASE}/drop")
    assert events == [GetFailed(sent, "HTTP/1.1 2")]


def test_an_answer_still_coming_when_the_get_timeout_passes_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held = threading.Event()

    def still_coming(url: str, *, timeout: float, context: ssl.SSLContext) -> NoReturn:
        held.wait(5)
        raise TimeoutError

    monkeypatch.setattr(run, "GET_TIMEOUT", 0.2)
    monkeypatch.setattr(urllib.request, "urlopen", still_coming)
    try:
        sent, events = answers("https://example.com/")
    finally:
        held.set()
    assert events == [GetFailed(sent, "no answer in 0.2 s")]


def test_a_get_asks_on_a_daemon_thread_with_tls_roots_and_3_s_and_a_refusal_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roots = ssl.create_default_context()
    refused = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    asked: list[tuple[str, float, ssl.SSLContext, bool]] = []

    def opened(url: str, *, timeout: float, context: ssl.SSLContext) -> NoReturn:
        asked.append((url, timeout, context, threading.current_thread().daemon))
        raise refused

    monkeypatch.setattr(run, "tls", lambda: roots)
    monkeypatch.setattr(urllib.request, "urlopen", opened)
    sent, events = answers("https://example.com/")
    assert asked == [("https://example.com/", 3.0, roots, True)]
    assert events == [GetFailed(sent, str(refused))]
