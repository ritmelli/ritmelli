import http.client
import http.server
import socket
import ssl
import urllib.request
from collections.abc import Iterator
from time import sleep
from typing import ClassVar, NoReturn
from unittest import mock

import pytest

from ritmelli.reports import post
from ritmelli.reports.post import Answer, Server
from ritmelli.update.download_test import local_url

ENVELOPE = b'{"event_id": "9c"}\n{"type": "event"}\n{"release": "\xc3\xa9"}\n'
CONTEXT = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


class Answering(http.server.BaseHTTPRequestHandler):
    reply: ClassVar[bytes] = b""
    received: ClassVar[list[tuple[str, str, str, bytes]]] = []

    def do_POST(self) -> None:
        kind, auth = self.headers["Content-Type"], self.headers["X-Sentry-Auth"]
        body = self.rfile.read(int(self.headers["Content-Length"]))
        Answering.received.append((self.path, kind, auth, body))
        self.wfile.write(Answering.reply)


@pytest.fixture
def dsn(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setattr(post, "tls", lambda: CONTEXT)
    Answering.received.clear()
    for url in local_url(Answering, "4512"):
        yield url.replace("//", "//0123abcd@")


def answered(dsn: str, reply: bytes) -> Answer:
    Answering.reply = reply
    return Server(dsn).post(ENVELOPE)


def test_an_envelope_reaches_its_project_whole_unless_a_no_comes_during_the_lookup(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert answered(dsn, b"HTTP/1.1 200 OK\r\n\r\n") == Answer(200, 0.0)
    assert Answering.received[-1] == (
        "/api/4512/envelope/",
        "application/x-sentry-envelope",
        "Sentry sentry_version=7, sentry_key=0123abcd, sentry_client=ritmelli",
        ENVELOPE,
    )
    lookup = mock.Mock(wraps=socket.getaddrinfo)
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    with pytest.raises(post.Withdrawn):
        Server(dsn).post(ENVELOPE, lambda: not lookup.called)
    while len(Answering.received) < 2:
        sleep(0.01)
    assert Answering.received[-1][3] == b""


def test_the_longest_wait_the_server_asks_for_comes_with_any_status(dsn: str) -> None:
    refused = b"HTTP/1.1 429 Too Many Requests\r\nRetry-After: 60"
    taken = b"HTTP/1.1 200 OK"
    limits = b"\r\nX-Sentry-Rate-Limits: 30:error:key"
    date = b"\r\nRetry-After: Wed, 21 Oct 2026 07:28:00 GMT"
    replies = {
        refused: Answer(429, 60.0),
        refused + limits: Answer(429, 60.0),
        refused + limits + b",90:default:key": Answer(429, 90.0),
        taken + limits + b", 2700:session:key": Answer(200, 2700.0),
        taken + limits.replace(b"30", b"0.5"): Answer(200, 0.5),
        taken + limits + b", 30.75:error:key, 1.2.3:error:key": Answer(200, 30.75),
        b"HTTP/1.1 503 Service Unavailable" + date: Answer(503, 0.0),
    }
    for reply, answer in replies.items():
        assert answered(dsn, reply + b"\r\n\r\n") == answer, reply


def test_a_reply_cut_in_its_status_line_gives_no_status(dsn: str) -> None:
    assert answered(dsn, b"HTTP/1.1 2") == Answer(None, 0.0)
    assert len(Answering.received) == 1


def test_a_server_that_hangs_gives_no_status(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    waited_on: list[str] = []

    def hung(connection: http.client.HTTPConnection) -> NoReturn:
        waited_on.append(connection.host)
        raise TimeoutError

    monkeypatch.setattr(http.client.HTTPConnection, "getresponse", hung)
    assert answered(dsn, b"") == Answer(None, 0.0)
    assert waited_on == ["127.0.0.1"]


def test_a_redirect_is_the_answer_and_https_takes_the_roots_of_the_port(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[float, ssl.SSLContext]] = []

    class Unencrypted(http.client.HTTPConnection):
        def __init__(
            self, host: str, *, timeout: float, context: ssl.SSLContext
        ) -> None:
            asked.append((timeout, context))
            super().__init__(host, timeout=timeout)

    monkeypatch.setattr(http.client, "HTTPSConnection", Unencrypted)
    moved = b"HTTP/1.1 302 Found\r\nLocation: /login\r\n\r\n"
    assert answered(dsn.replace("http", "https"), moved) == Answer(302, 0.0)
    assert asked == [(post.TIMEOUT, CONTEXT)]


def test_a_post_reads_the_proxy_of_the_pc_good_or_bad_and_not_the_certificates_again(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server("http://0123abcd@example.com/4512")
    monkeypatch.delattr(post, "tls")
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"http": dsn})
    Answering.reply = b"HTTP/1.1 200 OK\r\n\r\n"
    assert server.post(ENVELOPE) == Answer(200, 0.0)
    assert Answering.received[-1][0] == "http://example.com/api/4512/envelope/"
    single_slash = {"http": "http:/127.0.0.1:9"}
    monkeypatch.setattr(urllib.request, "getproxies", lambda: single_slash)
    assert server.post(ENVELOPE) == Answer(None, 0.0)
