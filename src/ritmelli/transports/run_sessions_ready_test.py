import json
from collections.abc import Callable, Iterator
from http.client import HTTPResponse
from pathlib import Path
from queue import SimpleQueue
from typing import Any, get_args
from unittest.mock import Mock

import pytest

from ritmelli.audio.raw_voice.gate import Blocked
from ritmelli.features.session.on_session_voice_changed_test import SAID
from ritmelli.ports.invite import run as invite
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


@pytest.fixture
def relay(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The fixture of the invite tests takes any line of the app for a leak."""
    Relay.asked.clear()
    for url in local_url(Relay, ""):
        monkeypatch.setattr(invite, "RELAY", url.rstrip("/"))
        yield


def offer(events: HTTPResponse, until: Callable[[Any], object]) -> Any:
    while not until(now := heard(events)["state"]["session"]["offer"]):
        pass
    return now


@pytest.mark.usefixtures("first")
def test_a_link_asks_the_relay_once_and_only_a_yes_opens_the_child_with_its_voice(
    monkeypatch: pytest.MonkeyPatch, relay: None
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
        Relay.status, Relay.body, Relay.fields = 200, GOOD, ()
        posted(address, "offer_session", {"invite": INVITE})
        shown = offer(events, lambda now: now and now["place"])
        assert (shown["invite"], shown["place"]) == (INVITE, "Turma do sábado / Geral")
        posted(address, "decline_session", {})
        offer(events, lambda now: now is None)
        assert open_child.call_count == 0
        posted(address, "offer_session", {"invite": INVITE})
        offer(events, lambda now: now and now["place"])
        posted(address, "accept_session", {"invite": INVITE, "voice": True})
        given = json.loads(lines.get(timeout=1))
    finally:
        running.close()
    argv = [each.args[0] for each in open_child.call_args_list]
    assert argv == [app_argv("--session")]
    opened = given["invite"], given["voice"], given["port"]
    assert opened == (INVITE, True, running.port)
    invites = [json.loads(body)["invite"] for _path, _type, body in Relay.asked]
    assert invites == [INVITE, INVITE]


@pytest.mark.usefixtures("first")
def test_nothing_the_settings_file_holds_of_a_session_comes_in(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    values: dict[str, object] = {
        "mix.volume": 0.25,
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
    assert now["state"]["session"] == {"ready": True, "voice_ready": True, **empty}
    assert (now["state"]["mix"]["volume"], capsys.readouterr().err) == (0.25, "")


def test_the_alert_has_an_answer_to_each_reason_of_the_gate_and_to_no_other() -> None:
    assert {*get_args(Blocked)} == {*SAID} - {"of_a_newer_version", None}
