import http.server
import json
import ssl
from collections.abc import Iterator
from dataclasses import replace
from queue import SimpleQueue
from typing import Any, ClassVar

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.invite import run
from ritmelli.ports.invite.effects import (
    FindInvite,
    InviteFound,
    InviteRefused,
    InviteUnreached,
)
from ritmelli.ports.invite.mock_test import LANE, SIGNS
from ritmelli.update.download_test import local_url

INVITE = "_Saturday-0123456789_aBcDeFgHiJkLmNoPqRsTuVwXyZ-"
SIZED = [(SIGNS[:size], lane) for size in (22, 43, 64) for lane in (None, LANE)]
ASKED = (("Saturday-0123456789_aBcDeF", None), *SIZED, (INVITE, LANE))
GOOD = '{"place": "Turma do sábado / Geral", "by": "Ana", "expires_in_s": 540}'.encode()
CUT = 0


class Relay(http.server.BaseHTTPRequestHandler):
    """A field that is a number is a length. Once its body is past the limit, or has the
    empty line that ends its chunks, it waits for the app to hang up first."""

    status: ClassVar[int] = 200
    body: ClassVar[bytes] = b""
    fields: ClassVar[tuple[int | str, ...]] = ()
    asked: ClassVar[list[tuple[str, str | None, bytes]]] = []
    heads: ClassVar[set[str]] = set()

    def do_POST(self) -> None:
        sent = self.rfile.read(int(self.headers["Content-Length"] or 0))
        Relay.asked.append((self.path, self.headers["Content-Type"], sent))
        Relay.heads.add(str(self.headers).replace(f"Length: {len(sent)}", ""))
        if Relay.status == CUT:
            self.wfile.write(b"HTTP/1.1 2")
            return
        self.send_response(Relay.status)
        for given in Relay.fields:
            field = given if isinstance(given, str) else f"Content-Length: {given}"
            self.send_header(*field.split(": "))
        self.end_headers()
        self.wfile.write(Relay.body)
        if len(Relay.body) > run.MOST_BYTES or Relay.body.endswith(b"\r\n\r\n"):
            self.rfile.read(1)

    do_GET = do_POST


@pytest.fixture(autouse=True)
def local_relay(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    recorded: list[dict[str, Any]],
) -> Iterator[None]:
    caplog.set_level(0)
    no_roots = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    monkeypatch.setattr(run, "tls", lambda: no_roots)
    Relay.asked, Relay.heads = [], set()
    for url in local_url(Relay, ""):
        monkeypatch.setattr(run, "RELAY", url.rstrip("/"))
        yield
    printed, errors = capfd.readouterr()
    assert (printed, caplog.get_records("call")) == ("", []) and INVITE not in errors
    assert not any(INVITE[at : at + 6] in errors for at in range(len(INVITE) - 5))
    assert recorded == [] and len(Relay.heads) < 2


def asked(invite: str, lane: str | None) -> tuple[FindInvite, Event]:
    Relay.asked.clear()
    sent = FindInvite(invite, lane=lane)
    told: SimpleQueue[Event] = SimpleQueue()
    run.find_invite(sent, told.put)
    event = told.get()
    assert isinstance(event, InviteFound | InviteRefused | InviteUnreached)
    assert event.of is sent and (sent.invite, sent.lane) == (invite, lane)
    assert Relay.asked[0][2] == f'{{"invite": "{invite}"}}'.encode()
    return sent, event


def answer(status: int, body: bytes, *fields: int | str) -> tuple[FindInvite, Event]:
    Relay.status, Relay.body, Relay.fields = status, body, fields
    *others, (sent, event) = [asked(*each) for each in ASKED]
    assert {replace(each, of=sent) for _, each in others} == {event}
    return sent, event


def test_the_invite_goes_in_the_body_and_its_place_and_who_made_it_come_back() -> None:
    sent, event = answer(200, GOOD)
    assert event == InviteFound(sent, place="Turma do sábado / Geral", by="Ana")
    body = b'{"invite": "_Saturday-0123456789_aBcDeFgHiJkLmNoPqRsTuVwXyZ-"}'
    assert Relay.asked == [("/session/v1/invite", "application/json", body)]


def test_each_text_comes_back_on_one_line_cut_at_the_limit() -> None:
    kept = "\U0001f469\u200d\U0001f4bb\ufe0f  \u0928\u0940\u20dd\u02b0\u01c5\u2167\xbd1"
    kept += "_-(\xab\xbb)+$^\U0001fae9\uf8ff\ud800e\u0301"
    said = {
        "place": f"\0\u2028 {kept}{'x' * 22}\u2029\u2028{'x' * 49}\xa0y\u2029",
        "by": f"\u2029\u3000{kept}\r\n\u2028\u2029{'n' * 100}\u2028",
    }
    sent, event = answer(200, json.dumps(said, indent=1).encode())
    assert event == InviteFound(sent, place=kept + "x" * 71, by=kept + "n" * 72)


def test_a_404_is_an_invite_that_was_used_or_expired() -> None:
    sent, event = answer(404, b"{}")
    assert event == InviteRefused(sent)


def test_any_other_status_is_no_answer_even_with_a_place() -> None:
    for status in (201, 202, 203, 206, 400, 401, 403, 410, 429, 500, 503):
        sent, event = answer(status, GOOD)
        assert event == InviteUnreached(sent)


def test_a_text_that_is_blank_absent_or_no_text_is_no_answer() -> None:
    for said in (
        {"place": " \0", "by": "Ana"},
        {"place": "Here", "by": "\0\u3000"},
        {"by": "Ana"},
        {"place": "Here"},
        {"place": 7, "by": "Ana"},
        {"place": "Here", "by": None},
    ):
        sent, event = answer(200, json.dumps(said).encode())
        assert event == InviteUnreached(sent)


def test_a_reply_past_the_limit_or_not_whole_is_no_answer() -> None:
    said, coded = b'{"place": "Here", "by": "Ana"}', "Transfer-Encoding: chunked"
    full, over = said.ljust(4096), said.ljust(4096) + b"!"
    chunks = b"1\r\n{\r\n1d\r\n" + said[1:] + b"\r\n0\r\n\r\n"
    trailed = chunks[:-2] + b"Via: ab\r\n\r\n"
    padded, bom = "Content-Length: 30 ", b"\xef\xbb\xbf" + said
    good = (full, 4096), (said, 30, padded), (bom,), (chunks, coded), (trailed, coded)
    for body, *fields in good:
        sent, event = answer(200, body, *fields)
        assert event == InviteFound(sent, place="Here", by="Ana")
    joined, spaced = "Content-Length: 30, 128", "Content-Length : 128"
    sizes = [(31,), (-30,), (30, 128), (30, 30, 128), (30, 128, 30), (128, 30, 30)]
    bad: list[tuple[bytes, *tuple[int | str, ...]]] = [(said, *each) for each in sizes]
    bad += [(said, joined), (said, 30, spaced), (over, 30, 4097), (said, 128, 30)]
    bad += [(said, 30, 29), (said, 30, 30, 30, 128), (said, "Content-Length: 30, 30")]
    bad += [(chunks[:cut], coded) for cut in range(-5, 0)]
    bad += [(trailed[:-5], coded), (chunks[:-2] + b"\n", coded), (chunks, coded, 128)]
    below, huge = b"-1\r\n\r\n", b"-8000000000000001\r\n\r\n"
    bad += [(each + chunks, coded) for each in (below, huge)]
    bad += [(chunks.replace(b"1d", below + b"1d"), coded)]
    bad += [(b"0" * 99_999, coded), (over,), (full + b" ",), (said[:-1],), (said * 2,)]
    bad += [(b"\f" + said,), (said + b"!",)]
    bad += [(said.replace(b"er", each),) for each in (b"\n", b"\xff")]
    for body, *fields in bad:
        sent, event = answer(200, body, *fields)
        assert event == InviteUnreached(sent)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(run, "MOST_BYTES", 99_999)
        sent, event = answer(200, b"[" * 99_999)
    assert event == InviteUnreached(sent)
