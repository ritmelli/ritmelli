import http.client
import http.server
import json
import ssl
import threading
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import replace
from queue import SimpleQueue
from typing import Any, ClassVar
from unittest.mock import ANY, Mock, patch

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.invite import run
from ritmelli.ports.invite.effects import InviteFound, InviteRefused, InviteUnreached
from ritmelli.ports.invite.mock_test import LANE, SIGNS
from ritmelli.ports.invite.run import find_invite
from ritmelli.update.download_test import local_url

INVITE = "_Saturday-0123456789_aBcDeFgHiJkLmNoPqRsTuVwXyZ-"
SIZED = [(SIGNS[:size], lane) for size in (22, 43, 64) for lane in (None, LANE)]
ASKED = (("Saturday-0123456789_aBcDeF", None), *SIZED, (INVITE, LANE))
GOOD = '{"place": "Turma do sábado / Geral", "by": "Ana", "expires_in_s": 540}'.encode()
HINT = b"HTTP/1.1 103 Early Hints\r\nLink: </a.css>; rel=preload\r\n\r\n"


class Relay(http.server.BaseHTTPRequestHandler):
    """After a body past the limit, or the end of chunks, the app hangs up first."""

    status, early, body = 200, b"", b""
    fields: ClassVar[tuple[int | str, ...]] = ()
    asked: ClassVar[list[tuple[str, str | None, bytes]]] = []
    heads: ClassVar[set[str]] = set()

    def do_POST(self) -> None:
        sent = self.rfile.read(int(self.headers["Content-Length"] or 0))
        Relay.asked.append((self.path, self.headers["Content-Type"], sent))
        head = f"{self.command} {self.headers}".replace(f"Length: {len(sent)}", "")
        Relay.heads.add(head)
        with suppress(ConnectionError):
            self.wfile.write(Relay.early)
            if not Relay.status:
                return
            self.send_response(Relay.status)
            for given in Relay.fields:
                field = given if isinstance(given, str) else f"Content-Length: {given}"
                self.send_header(*field.split(": "))
            self.end_headers()
            self.wfile.write(Relay.body)
            if len(Relay.body) > run.MOST_BYTES or Relay.body.endswith(b"\r\n\r\n"):
                self.rfile.read(1)

    do_GET = do_HEAD = do_PUT = do_POST
    log_message = Mock()


@pytest.fixture(autouse=True)
def local_relay(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    recorded: list[dict[str, Any]],
) -> Iterator[None]:
    caplog.set_level(0)
    monkeypatch.setattr(run, "tls", lambda: ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    Relay.asked, Relay.heads, Relay.early = [], set(), b""
    for url in local_url(Relay, ""):
        monkeypatch.setattr(run, "RELAY", url.rstrip("/"))
        yield
    assert not (any(capfd.readouterr()) or caplog.get_records("call") or recorded)
    assert len(Relay.heads) < 2 and all(h.startswith("POST ") for h in Relay.heads)


def send(invite: str, lane: str | None) -> tuple[Any, SimpleQueue[Any]]:
    sent, told = run.FindInvite(invite, lane=lane), SimpleQueue[Any]()
    find_invite(sent, lambda event: told.put((event, threading.current_thread())))
    return sent, told


def heard(told: SimpleQueue[Any], sent: Any, *given: str | None) -> Event:
    """The only event, once the thread that sent it is over."""
    event, teller = told.get()
    teller.join()
    assert told.empty() and teller.daemon
    assert isinstance(event, InviteFound | InviteRefused | InviteUnreached)
    assert event.of is sent and (sent.invite, sent.lane) == given
    return event


def asked(invite: str, lane: str | None) -> tuple[Any, Any]:
    Relay.asked.clear()
    sent, told = send(invite, lane)
    event = heard(told, sent, invite, lane)
    assert Relay.asked[0][2] == f'{{"invite": "{invite}"}}'.encode()
    return sent, event


def answer(status: int, body: bytes, *fields: int | str) -> tuple[Any, Event]:
    Relay.status, Relay.body, Relay.fields = status, body, fields
    *others, (sent, event) = [asked(*each) for each in ASKED]
    assert {replace(each, of=sent) for _, each in others} == {event}
    return sent, event


def test_the_invite_goes_in_the_body_and_its_place_and_who_made_it_come_back() -> None:
    for Relay.early in (HINT, HINT * 2, HINT * 10, HINT.replace(b"103", b"102"), b""):
        for sent, event in (answer(200, GOOD), answer(200, GOOD, len(GOOD))):
            assert event == InviteFound(sent, place="Turma do sábado / Geral", by="Ana")
    assert Relay.asked == [("/session/v1/invite", "application/json", ANY)]


def test_each_text_comes_back_on_one_line_cut_at_the_limit() -> None:
    kept = "\U0001f469\u200d\U0001f4bb\ufe0f  \u0928\u0940\u20dd\u02b0\u01c5\u2167\xbd1"
    kept += "_-(\xab\xbb)+$^\U0001fae9\uf8ff\ud800e\u0301"
    place = f"\0\u2028 {kept}{'x' * 22}\u2029\u0085\u2028{'x' * 49}\xa0y\u2029"
    by = f"\u2029\u3000{kept}\r\n\u2028\u2029{'n' * 100}\u2028"
    sent, event = answer(200, json.dumps({"place": place, "by": by}, indent=1).encode())
    assert event == InviteFound(sent, place=kept + "x" * 71, by=kept + "n" * 72)


def test_a_404_is_an_invite_that_was_used_or_expired() -> None:
    for Relay.early in (b"", HINT, HINT + HINT.replace(b"103", b"199")):
        for body, *fields in ((b"{}",), (b"{}", 2), (b"",), (b"", 0), (b"{}", 128)):
            sent, event = answer(404, body, *fields)
            assert event == InviteRefused(sent)
        with patch("http.client.HTTPResponse.read", side_effect=ConnectionResetError):
            sent, event = answer(404, b"{}", 128)
            assert event == InviteRefused(sent)


def test_any_other_status_is_no_answer_even_with_a_place() -> None:
    for status in (201, 202, 203, 206, 400, 401, 403, 410, 429, 500, 503):
        sent, event = answer(status, GOOD)
        assert event == InviteUnreached(sent)
    Relay.early = HINT.replace(b"103", b"101")
    sent, event = answer(200, GOOD)
    assert event == InviteUnreached(sent)
    Relay.early = HINT * 11
    reply = http.client.HTTPResponse
    with patch.object(reply, "begin", autospec=True, side_effect=reply.begin) as reads:
        sent, event = answer(200, GOOD)
    assert event == InviteUnreached(sent)
    assert reads.call_count == (run.MOST_INTERIM + 1) * len(ASKED)


def test_a_text_that_is_blank_absent_or_no_text_is_no_answer() -> None:
    blank = {"place": " \0", "by": "Ana"}, {"place": "Here", "by": "\0\u3000"}
    absent = {"by": "Ana"}, {"place": "Here"}, [["place", "Here"], ["by", "Host"]]
    other = {"place": 7, "by": "Ana"}, {"place": "Here", "by": None}
    for said in (*blank, *absent, *other):
        sent, event = answer(200, json.dumps(said).encode())
        assert event == InviteUnreached(sent)


def test_a_reply_past_the_limit_or_not_whole_is_no_answer() -> None:
    said, coded = b'{"place": "Here", "by": "Ana"}', "Transfer-Encoding: chunked"
    full, over = said.ljust(4096), said.ljust(4096) + b"!"
    chunks = b"1\r\n{\r\n1d\r\n" + said[1:] + b"\r\n0\r\n\r\n"
    trailed = chunks[:-2] + b"Via: ab\r\n\r\n"
    padded, bom = "Content-Length: 30 ", b"\xef\xbb\xbf" + said
    spaced, fed = "Transfer-Encoding: \tChunked \t", f"{coded}\f"
    good = (full, 4096), (said, 30, padded), (bom,), (chunks, coded), (trailed, coded)
    for body, *fields in (*good, (chunks, spaced), (chunks + b"!", spaced)):
        sent, event = answer(200, body, *fields)
        assert event == InviteFound(sent, place="Here", by="Ana")
    joined, unnamed = "Content-Length: 30, 128", "Content-Length : 128"
    sizes = [(31,), (-30,), (30, 128), (30, 30, 128), (30, 128, 30), (128, 30, 30)]
    bad: list[tuple[bytes, *tuple[int | str, ...]]] = [(said, *each) for each in sizes]
    bad += [(said, joined), (said, 30, unnamed), (over, 30, 4097), (said, 128, 30)]
    bad += [(said, 30, 29), (said, 30, 30, 30, 128), (said, "Content-Length: 30, 30")]
    bad += [(chunks[:cut], each) for each in (coded, spaced) for cut in range(-5, 0)]
    bad += [(trailed[:-5], coded), (chunks[:-2] + b"\n", coded), (chunks, coded, 128)]
    below, huge = b"-1\r\n\r\n", b"-8000000000000001\r\n\r\n"
    bad += [(below + chunks, coded), (huge + chunks, coded), (chunks + b"!", fed)]
    bad += [(chunks.replace(b"1d", below + b"1d"), coded), (b"0" * 99_999, coded)]
    alone = over, GOOD.ljust(4097), said[:-1], said * 2, b"\f" + said, said + b"!"
    bad += [(said.replace(b"er", each),) for each in (b"\n", b"\xff")]
    for body, *fields in (*bad, *((each,) for each in alone)):
        sent, event = answer(200, body, *fields)
        assert event == InviteUnreached(sent)
    with pytest.MonkeyPatch.context() as limits:
        limits.setattr(run, "MOST_BYTES", 99_999)
        sent, event = answer(200, b"[" * 99_999)
        assert event == InviteUnreached(sent)
        limits.setattr(run, "TIMEOUT", 0.2)
        sent, event = answer(200, b"20\r\n" + said + b"\r\n\r\n", spaced)
    assert event == InviteUnreached(sent)
