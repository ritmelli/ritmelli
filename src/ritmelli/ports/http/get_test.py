import http.client
import http.server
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


@pytest.fixture(autouse=True)
def local_http(monkeypatch: pytest.MonkeyPatch) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    monkeypatch.setattr(run, "tls", lambda: context)
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    return context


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
    asking: SimpleQueue[tuple[threading.Thread, float]] = SimpleQueue()
    urlopen = urllib.request.urlopen

    def late(
        url: str, *, timeout: float, context: ssl.SSLContext
    ) -> http.client.HTTPResponse:
        asking.put((threading.current_thread(), timeout))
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
    asker, timeout = asking.get(timeout=1)
    asker.join()
    assert timeout == run.GET_TIMEOUT
    assert asking.empty()
    assert told.empty()


def test_two_gets_still_asking_leave_the_general_rail_to_a_post_behind_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answering = threading.Event()
    urlopen = urllib.request.urlopen

    def held(
        url: str | urllib.request.Request, *, timeout: float, context: ssl.SSLContext
    ) -> http.client.HTTPResponse:
        if isinstance(url, str):
            answering.wait(5)
        return urlopen(url, timeout=timeout, context=context)

    monkeypatch.setattr(urllib.request, "urlopen", held)
    first, second = Get(f"{BASE}/ok"), Get(f"{BASE}/forbidden")
    behind = Post(f"{BASE}/ok", b"")
    told: SimpleQueue[Event] = SimpleQueue()
    run.get(first, told.put)
    run.get(second, told.put)
    run.post(behind, told.put)
    assert told.get_nowait() == Posted(behind, 204)
    assert told.empty()
    answering.set()
    assert {told.get(timeout=1), told.get(timeout=1)} == {
        Got(first, 204),
        Got(second, 403),
    }


def test_a_get_asks_and_tells_on_daemon_threads_with_the_tls_context_and_a_refusal_fails(
    monkeypatch: pytest.MonkeyPatch,
    local_http: ssl.SSLContext,
) -> None:
    refused = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    asked: list[tuple[str, float, ssl.SSLContext, bool]] = []

    def opened(url: str, *, timeout: float, context: ssl.SSLContext) -> NoReturn:
        asked.append((url, timeout, context, threading.current_thread().daemon))
        raise refused

    monkeypatch.setattr(urllib.request, "urlopen", opened)
    sent = Get("https://example.com/")
    told: SimpleQueue[tuple[Event, bool]] = SimpleQueue()
    run.get(sent, lambda event: told.put((event, threading.current_thread().daemon)))
    assert told.get(timeout=1) == (GetFailed(sent, str(refused)), True)
    assert asked == [("https://example.com/", 3.0, local_http, True)]
