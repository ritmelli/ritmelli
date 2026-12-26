import http.server
import json
import threading
import urllib.request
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

INVITE = "saturday-0123456789abcdef"
GOOD = '{"place": "Turma do sábado / Geral", "by": "Ana", "expires_in_s": 540}'.encode()
CUT = 0
MOVED = 302


class Relay(http.server.BaseHTTPRequestHandler):
    status: ClassVar[int] = 200
    body: ClassVar[bytes] = b""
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
        self.end_headers()
        self.wfile.write(Relay.body)

    def do_GET(self) -> None:
        Relay.asked.append((self.path, None, b""))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(GOOD)


SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Relay)
threading.Thread(target=SERVER.serve_forever, daemon=True).start()


@pytest.fixture
def local_relay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run, "RELAY", f"http://127.0.0.1:{SERVER.server_port}")
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    Relay.asked.clear()


pytestmark = pytest.mark.usefixtures("local_relay")


def answer(status: int, body: bytes) -> tuple[FindInvite, Event]:
    Relay.status, Relay.body = status, body
    sent = FindInvite(INVITE)
    told: SimpleQueue[Event] = SimpleQueue()
    run.find_invite(sent, told.put)
    return sent, told.get()


def test_the_invite_goes_in_the_body_and_its_place_and_who_made_it_come_back() -> None:
    sent, event = answer(200, GOOD)
    assert event == InviteFound(sent, "Turma do sábado / Geral", "Ana")
    body = b'{"invite": "saturday-0123456789abcdef"}'
    assert Relay.asked == [("/session/v1/invite", "application/json", body)]


def test_each_text_comes_back_on_one_line_of_at_most_100_letters() -> None:
    said = {"place": f"\0 {'x' * 99} y", "by": f"A\r\n{'n' * 100}"}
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


def test_a_reply_of_4096_bytes_is_read_whole_and_one_byte_more_is_no_answer() -> None:
    said = b'{"place": "Here", "by": "Ana", "later": "%s"}'
    room = 4096 - len(said % b"")
    sent, event = answer(200, said % (b"x" * room))
    assert event == InviteFound(sent, "Here", "Ana")
    sent, event = answer(200, said % (b"x" * (room + 1)))
    assert event == InviteUnreached(sent)
