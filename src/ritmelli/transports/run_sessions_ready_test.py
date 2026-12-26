import json
from collections.abc import Callable, Iterator
from http.client import HTTPResponse
from pathlib import Path
from queue import SimpleQueue
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.ports.invite import run as invites
from ritmelli.ports.invite.run_test import GOOD, INVITE, Relay
from ritmelli.ports.process.child import app_argv
from ritmelli.ports.session import run as session
from ritmelli.transports import run
from ritmelli.transports.events_test import EVENTS
from ritmelli.transports.run_data_test import posted
from ritmelli.transports.run_sound_test import saved
from ritmelli.transports.run_test import asked, heard
from ritmelli.transports.run_test import first as first
from ritmelli.update.download_test import local_url

USED = "a_link-used-before-0123456789"


@pytest.fixture
def relay(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The fixture of the invite tests takes any line of the app for a leak."""
    Relay.asked.clear()
    for url in local_url(Relay, ""):
        monkeypatch.setattr(invites, "RELAY", url.rstrip("/"))
        yield


def offer(events: HTTPResponse, until: Callable[[Any], object]) -> Any:
    while not until(now := heard(events)["state"]["session"]["offer"]):
        pass
    return now


def answered(now: Any) -> object:
    return now and (now["place"] or now["error"])


@pytest.mark.usefixtures("first", "relay")
def test_a_link_asks_the_relay_once_and_only_a_yes_opens_the_child_with_no_voice(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    lines = SimpleQueue[str]()
    child = Mock(send=lines.put)
    open_child = Mock(return_value=child)
    monkeypatch.setattr(session, "open_child", open_child)
    running = run.served(0)
    address = f"{run.HOST}:{running.port}"
    try:
        events = asked(address, "GET", EVENTS)
        _caps, now = heard(events), heard(events)
        assert (now["state"]["session"]["ready"], Relay.asked) == (True, [])
        said = (404, b"{}", USED, None), (200, GOOD, INVITE, "Turma do sábado / Geral")
        for status, body, invite, place in said:
            Relay.status, Relay.body, Relay.fields = status, body, ()
            posted(address, "offer_session", {"invite": invite})
            shown = offer(events, answered)
            assert (shown["invite"], shown["place"]) == (invite, place)
            posted(address, "decline_session", {})
            offer(events, lambda now: now is None)
        assert open_child.call_count == 0
        posted(address, "offer_session", {"invite": INVITE})
        offer(events, answered)
        posted(address, "accept_session", {"invite": INVITE, "voice": True})
        given = json.loads(lines.get(timeout=1))
    finally:
        running.close()
    logged = "".join([*capfd.readouterr(), caplog.text])
    assert (INVITE in logged, USED in logged) == (False, False)
    argv = [each.args[0] for each in open_child.call_args_list]
    assert argv == [app_argv("--session")]
    opened = given["invite"], given["voice"], given["port"]
    assert opened == (INVITE, False, running.port)
    invites = [json.loads(body)["invite"] for _path, _type, body in Relay.asked]
    assert invites == [USED, INVITE, INVITE]


@pytest.mark.usefixtures("first")
def test_nothing_the_settings_file_holds_of_a_session_comes_in(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    values: dict[str, object] = {
        "mix.volume": 0.25,
        "session.voice_ready": True,
        "session.offer": {"invite": INVITE, "place": "Here", "by": "Ana"},
        "session.current": {"place": "There", "status": "on", "voice": True},
        "session.ended": {"key": "session.not_on", "params": {}, "text": "Over."},
    }
    saved(tmp_path, values)
    running = run.served(0)
    try:
        events = asked(f"{run.HOST}:{running.port}", "GET", EVENTS)
        _caps, now = heard(events), heard(events)
    finally:
        running.close()
    empty = {"offer": None, "current": None, "ended": None}
    assert now["state"]["session"] == {"ready": True, "voice_ready": False, **empty}
    assert (now["state"]["mix"]["volume"], capsys.readouterr().err) == (0.25, "")
