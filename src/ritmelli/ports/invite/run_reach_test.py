import socket
import ssl
import threading
import urllib.request
from queue import SimpleQueue
from typing import Any

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.invite import run
from ritmelli.ports.invite.effects import FindInvite, InviteUnreached
from ritmelli.ports.invite.run_test import CUT, GOOD, INVITE, Relay, answer
from ritmelli.ports.invite.run_test import local_relay as local_relay


def test_a_relay_that_hangs_up_leaves_the_rail_free_and_is_no_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    given = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    given.set_alpn_protocols(["the-given-tls"])
    connect = socket.create_connection
    asked: list[tuple[tuple[str, int], float, bool]] = []
    sent = FindInvite(INVITE)
    told: SimpleQueue[tuple[Event, bool]] = SimpleQueue()

    with socket.create_server(("127.0.0.1", 0)) as relay:

        def connected(
            address: tuple[str, int], timeout: float, _source: None
        ) -> socket.socket:
            asked.append((address, timeout, threading.current_thread().daemon))
            return connect(relay.getsockname(), timeout)

        monkeypatch.setattr(run, "tls", lambda: given)
        monkeypatch.setattr(urllib.request, "getproxies", dict)
        monkeypatch.setattr(socket, "create_connection", connected)
        run.find_invite(
            sent, lambda event: told.put((event, threading.current_thread().daemon))
        )
        caller, _ = relay.accept()
        with caller:
            assert b"the-given-tls" in caller.recv(65536)
            assert told.empty()
    assert told.get() == (InviteUnreached(sent), True)
    host = run.RELAY.removeprefix("https://")
    assert asked == [((host, 443), 10.0, True)]


@pytest.mark.usefixtures("local_relay")
def test_an_answer_still_coming_at_the_limit_is_no_answer_and_is_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    coming = threading.Event()
    waited: list[tuple[threading.Thread, threading.Thread, float | None]] = []
    opened, join = urllib.request.OpenerDirector.open, threading.Thread.join

    def late(opener: urllib.request.OpenerDirector, request: Any, **_: object) -> Any:
        coming.wait(5)
        return opened(opener, request)

    def joined(asker: threading.Thread, limit: float | None = None) -> None:
        waited.append((threading.current_thread(), asker, limit))
        join(asker, limit)

    monkeypatch.setattr(run, "TIMEOUT", 0.2)
    monkeypatch.setattr(threading.Thread, "join", joined)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", late)
    Relay.status, Relay.body, Relay.fields = 200, GOOD, ()
    sent = FindInvite(INVITE)
    told: SimpleQueue[Event] = SimpleQueue()
    run.find_invite(sent, told.put)
    event = told.get()
    coming.set()
    [(teller, asker, limit)] = waited
    join(asker)
    join(teller)
    assert (event, limit) == (InviteUnreached(sent), run.TIMEOUT)
    assert len(Relay.asked) == 1
    assert told.empty()


@pytest.mark.usefixtures("local_relay")
def test_a_redirect_is_no_answer_and_the_address_it_names_is_never_asked() -> None:
    sent, event = answer(302, b"", "Location: /elsewhere")
    assert event == InviteUnreached(sent)
    assert [path for path, *_ in Relay.asked] == ["/session/v1/invite"]


@pytest.mark.usefixtures("local_relay")
def test_a_reply_cut_in_its_status_line_is_no_answer() -> None:
    sent, event = answer(CUT, b"")
    assert event == InviteUnreached(sent)
