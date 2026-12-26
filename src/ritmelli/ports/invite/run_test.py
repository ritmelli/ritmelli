import http.server
import json
import urllib.request
from collections.abc import Iterator
from queue import SimpleQueue
from typing import ClassVar

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.invite import run
from ritmelli.ports.invite.effects import (
    FindInvite,
    InviteFound,
    InviteRefused,
    InviteUnreached,
)
from ritmelli.update.download_test import local_url

INVITE = "saturday-0123456789abcdef"
GOOD = '{"place": "Turma do sábado / Geral", "by": "Ana", "expires_in_s": 540}'.encode()
CUT = 0
MOVED = 302


class Relay(http.server.BaseHTTPRequestHandler):
    """Once its body is past the limit, it waits for the app to hang up first."""

    status: ClassVar[int] = 200
    body: ClassVar[bytes] = b""
    announced: ClassVar[int | None] = None
    asked: ClassVar[list[tuple[str, str | None, bytes]]] = []

    def do_POST(self) -> None:
        sent = self.rfile.read(int(self.headers["Content-Length"]))
        Relay.asked.append((self.path, self.headers["Content-Type"], sent))
        if Relay.status == CUT:
            self.wfile.write(b"HTTP/1.1 2")
            return
        self.send_response(Relay.status)
        if Relay.status == MOVED:
            self.send_header("Location", "/elsewhere")
        if Relay.announced is not None:
            self.send_header("Content-Length", str(Relay.announced))
        self.end_headers()
        self.wfile.write(Relay.body)
        if len(Relay.body) > run.MOST_BYTES:
            self.rfile.read(1)

    def do_GET(self) -> None:
        Relay.asked.append((self.path, None, b""))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(GOOD)


@pytest.fixture
def local_relay(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    Relay.asked.clear()
    Relay.announced = None
    for url in local_url(Relay, ""):
        monkeypatch.setattr(run, "RELAY", url.rstrip("/"))
        yield


pytestmark = pytest.mark.usefixtures("local_relay")


def answer(
    status: int, body: bytes, announced: int | None = None
) -> tuple[FindInvite, Event]:
    Relay.status, Relay.body, Relay.announced = status, body, announced
    sent = FindInvite(INVITE)
    told: SimpleQueue[Event] = SimpleQueue()
    run.find_invite(sent, told.put)
    return sent, told.get()


def test_the_invite_goes_in_the_body_and_its_place_and_who_made_it_come_back() -> None:
    sent, event = answer(200, GOOD)
    assert event == InviteFound(sent, "Turma do sábado / Geral", "Ana")
    body = b'{"invite": "saturday-0123456789abcdef"}'
    assert Relay.asked == [("/session/v1/invite", "application/json", body)]


def test_each_text_comes_back_on_one_line_cut_at_the_limit() -> None:
    said = {
        "place": f"\0\u2028 {'x' * 50}\u2029\u2028{'x' * 49} y\u2029",
        "by": f"\u2029A\r\n\u2028\u2029{'n' * 100}\u2028",
    }
    sent, event = answer(200, json.dumps(said).encode())
    assert event == InviteFound(sent, "x" * 99, "A" + "n" * 99)


def test_a_404_is_an_invite_that_was_used_or_expired() -> None:
    sent, event = answer(404, b"{}")
    assert event == InviteRefused(sent)


def test_any_other_status_is_no_answer_even_with_a_place() -> None:
    for status in (202, 503):
        sent, event = answer(status, GOOD)
        assert event == InviteUnreached(sent)


def test_a_text_that_is_blank_absent_or_no_text_is_no_answer() -> None:
    for said in (
        {"place": " \n", "by": "Ana"},
        {"place": "Here", "by": "\t"},
        {"by": "Ana"},
        {"place": "Here"},
        {"place": 7, "by": "Ana"},
        {"place": "Here", "by": None},
    ):
        sent, event = answer(200, json.dumps(said).encode())
        assert event == InviteUnreached(sent)


def test_a_reply_past_the_limit_or_not_whole_is_no_answer() -> None:
    said = b'{"place": "Here", "by": "Ana"}'
    longest = said.ljust(4096)
    sent, event = answer(200, longest, len(longest))
    assert event == InviteFound(sent, "Here", "Ana")
    sent, event = answer(200, said, len(said) + 1)
    assert event == InviteUnreached(sent)
    for body in (longest + b"!", longest + b" ", said[:-1]):
        sent, event = answer(200, body)
        assert event == InviteUnreached(sent)
