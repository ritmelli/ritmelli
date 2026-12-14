import http.client
import http.server
import socket
import ssl
import threading
import urllib.error
import urllib.request
from queue import SimpleQueue
from typing import NoReturn

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.http import run
from ritmelli.ports.http.effects import Get, GetFailed, Got, Post, Posted


class Answering(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/drop":
            self.wfile.write(b"HTTP/1.1 2")
        else:
            self.send_response(204 if self.path == "/ok" else 403)
            self.end_headers()

    do_POST = do_GET


SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answering)
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{SERVER.server_address[1]}"


def answers(url: str) -> tuple[Get, Event]:
    sent = Get(url)
    told: SimpleQueue[Event] = SimpleQueue()
    run.get(sent, told.put)
    return sent, told.get(timeout=1)


def test_an_answer_gives_its_status_and_an_error_status_is_an_answer_too() -> None:
    for path, status in (("/ok", 204), ("/forbidden", 403)):
        sent, event = answers(f"{BASE}{path}")
        assert event == Got(sent, status)


def test_a_reply_cut_in_its_status_line_fails_with_what_the_server_sent() -> None:
    sent, event = answers(f"{BASE}/drop")
    assert event == GetFailed(sent, "HTTP/1.1 2")


def test_an_answer_that_comes_past_the_get_timeout_fails_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held = threading.Event()
    asking: list[threading.Thread] = []
    urlopen = urllib.request.urlopen

    def late(
        url: str, *, timeout: float, context: ssl.SSLContext
    ) -> http.client.HTTPResponse:
        asking.append(threading.current_thread())
        held.wait(5)
        return urlopen(url, timeout=timeout, context=context)

    monkeypatch.setattr(run, "GET_TIMEOUT", 0.2)
    monkeypatch.setattr(urllib.request, "urlopen", late)
    sent = Get(f"{BASE}/ok")
    told: SimpleQueue[Event] = SimpleQueue()
    run.get(sent, told.put)
    try:
        assert told.get(timeout=1) == GetFailed(sent, "no answer in 0.2 s")
    finally:
        held.set()
    [asker] = asking
    asker.join()
    assert told.empty()


def test_two_gets_with_no_answer_leave_the_general_rail_to_a_post_behind_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(run, "GET_TIMEOUT", 0.2)
    told: SimpleQueue[Event] = SimpleQueue()
    with socket.create_server(("127.0.0.1", 0)) as mute:
        port = mute.getsockname()[1]
        first = Get(f"http://127.0.0.1:{port}/first")
        second = Get(f"http://127.0.0.1:{port}/second")
        behind = Post(f"{BASE}/ok", b"")
        run.get(first, told.put)
        run.get(second, told.put)
        run.post(behind, told.put)
        events = [told.get(timeout=1) for _ in range(3)]
    assert events[0] == Posted(behind, 204)
    assert {e.of for e in events[1:] if isinstance(e, GetFailed)} == {first, second}


def test_a_get_asks_and_tells_on_daemon_threads_with_tls_roots_and_3_s_and_a_refusal_fails(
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
    sent = Get("https://example.com/")
    told: SimpleQueue[tuple[Event, bool]] = SimpleQueue()
    run.get(sent, lambda event: told.put((event, threading.current_thread().daemon)))
    assert told.get(timeout=1) == (GetFailed(sent, str(refused)), True)
    assert asked == [("https://example.com/", 3.0, roots, True)]
