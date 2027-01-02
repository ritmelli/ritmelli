import json
import ssl
import threading
from itertools import product
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, Mock

import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel import Role, State
from ritmelli.kernel.codec import Json
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.build import Build
from ritmelli.ports.reports import run
from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports import post, sender, start
from ritmelli.reports.consent import started
from ritmelli.reports.installation import Installation
from ritmelli.reports.installation_test import YES
from ritmelli.reports.outline import registry_with_contract
from ritmelli.reports.post_test import Answering
from ritmelli.reports.post_test import dsn as dsn
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.spool import Spool
from ritmelli.reports.spool_test import names, refuse
from ritmelli.storage import disk

BUILT = Build("0.900.1", "c0", "test")
NOWHERE = "http://0123abcd@127.0.0.1:9/4512"
REAL = executors("run", ("ritmelli.ports.reports",))
EXECUTORS = executors("mock", EFFECT_PACKAGES) | REAL


class App:
    """The keeper with the sender beside it, in the order the app starts and stops."""

    def __init__(
        self, folder: Path, telemetry: TelemetryState, shown: str | None = "3", /
    ) -> None:
        state = State().put(telemetry)
        self.keeper = Keeper(registry_with_contract()[0], EXECUTORS, state)
        self.code, self.shown = Installation(folder), shown
        self.beside = start.ready(self.keeper, self.code, shown, folder)
        self.sender = self.beside and self.beside.sender
        self.keeper.start()
        self.stop = start.start(self.keeper, self.beside)

    def choose(self, *answers: bool) -> None:
        for on in answers:
            said: dict[str, Json] = {"on": on, "text": self.shown or "3"}
            self.keeper.submit("telemetry", said, Role.PC, "").result()

    def close(self) -> None:
        self.keeper.stop()
        self.stop()


@pytest.fixture(autouse=True)
def built(dsn: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(start, "DSN", {"test": dsn, "production": NOWHERE})
    monkeypatch.setattr(start, "build", lambda: BUILT)


def arrived() -> list[str]:
    heads = [body.split(b"\n")[0] for *_, body in Answering.received]
    return [json.loads(each)["event_id"] for each in heads]


def put(folder: Path, name: str, code: str | None, **more: Json) -> None:
    """More than one try, since the sender sweeps the file of a try from the disk."""
    report = REPORT | {"id": name, "installation": code} | more
    assert any(Spool(folder).put(report) for _ in range(5))


def test_nothing_starts_from_the_source_or_before_a_text_that_says_the_reports_go_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    for made, shown in ((None, "3"), (BUILT, "2"), (BUILT, None)):
        monkeypatch.setattr(start, "build", read := Mock(return_value=made))
        before = set(threading.enumerate())
        app = App(tmp_path / "reports", TelemetryState(), shown)
        app.choose(True)
        opened = {each.name for each in set(threading.enumerate()) - before}
        assert opened and sender.NAME not in opened
        app.choose(False)
        app.close()
        assert read.called == (shown == "3")
    assert (recorded, [*tmp_path.iterdir()]) == ([], [])


def test_with_no_yes_no_file_is_made_and_only_what_a_person_asked_for_leaves(
    tmp_path: Path,
) -> None:
    Answering.reply = b"HTTP/1.1 200 OK\r\n\r\n"
    folder = tmp_path / "reports"
    app = App(folder, TelemetryState())
    app.choose(False)
    app.close()
    assert not folder.exists()
    put(folder, "own", None)
    put(folder, "asked", None, by_person=True, opened=None)
    app = App(folder, TelemetryState())
    assert until(lambda: arrived() == ["asked"])
    app.close()
    assert "own" not in names(Spool(folder))
    assert not (folder / "installation.json").exists()


def test_a_yes_sends_what_has_its_code_and_a_no_takes_it_back_though_a_yes_follows(
    tmp_path: Path, dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(start, "DSN", {"test": NOWHERE, "production": dsn})
    published = Build("1.2.0", "c0", "production")
    monkeypatch.setattr(start, "build", lambda: published)
    Answering.reply = b"HTTP/1.1 503 Service Unavailable\r\n\r\n"
    app = App(tmp_path, TelemetryState(), "4")
    app.choose(True)
    assert until(lambda: app.code.id is not None) and app.sender
    code = app.code.id
    put(tmp_path, "own", code)
    app.sender.wake()
    assert until(lambda: arrived() == ["own"])
    app.close()
    app = App(tmp_path, app.keeper.snapshot().state[TelemetryState], "4")
    assert until(lambda: arrived() == ["own", "own"])
    app.choose(False, True)
    assert until(lambda: app.code.id not in (None, code))
    app.close()
    assert (names(Spool(tmp_path)), len(arrived())) == ([], 2)
    put(tmp_path, "own", app.code.id)
    app = App(tmp_path, app.keeper.snapshot().state[TelemetryState], "5")
    assert until(lambda: names(Spool(tmp_path)) == [])
    app.close()
    assert len(arrived()) == 2


def test_what_cannot_be_read_at_the_start_stops_the_sending_and_not_the_taking_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    unread = ((start, "build", FileNotFoundError), (start, "build", UnicodeError))
    for module, name, error in (*unread, (post, "tls", ssl.SSLError)):
        folder = tmp_path / error.__name__
        Installation(folder).draw(lambda: True)
        code = Installation(folder).id
        put(folder, "own", code)
        with monkeypatch.context() as at_the_start:
            at_the_start.setattr(module, name, Mock(side_effect=error))
            app = App(folder, YES)
        assert app.sender and run.taking_back == [app.sender.take_back_code]
        assert names(Spool(folder)) == ["own"]
        app.choose(False, True)
        assert until(lambda at=app.code, old=code: at.id not in (None, old))
        app.close()
        assert names(Spool(folder)) == [] and Installation(folder).id != code
        for saved in (TelemetryState(), TelemetryState("on", "2")):
            put(folder, "own", code)
            with monkeypatch.context() as at_the_start:
                at_the_start.setattr(module, name, Mock(side_effect=error))
                App(folder, saved).close()
            assert names(Spool(folder)) == [] and Installation(folder).id is None
    told = [(each["where"], each["fault"]["type"]) for each in recorded]
    assert (told, arrived()) == ([(sender.NAME, "SSLError")], [])


def test_a_no_where_nothing_may_leave_takes_back_what_a_later_yes_would_send(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    Answering.reply = b"HTTP/1.1 200 OK\r\n\r\n"
    unread, none = disk.Unreadable("held"), TelemetryState()
    no, no_then_yes = (TelemetryState("off", "2"), ()), (YES, (False, True))
    ways = ((BUILT, None, 0), (None, "3", 0), (BUILT, "2", 0), (BUILT, "2", 1))
    kept = ((YES, ()), (none, ()), (none, (True,)))
    answers = (*kept, (YES, (False,)), no_then_yes, no)
    for n, ((made, shown, refused), given) in enumerate(product(ways, answers)):
        folder, (saved, said) = tmp_path / str(n), given
        Installation(folder).draw(lambda: True)
        put(folder, "own", code := Installation(folder).id)
        put(folder, "asked", None, by_person=True, opened=None)
        with monkeypatch.context() as opening:
            opening.setattr(start, "build", Mock(return_value=made))
            if refused:
                refuse(opening, "stat", folder)
                opening.setattr(disk, "read", Mock(return_value=unread))
            app = App(folder, saved, shown)
        app.choose(*said)
        if refused and given not in kept:
            assert until(lambda at=folder: Installation(at).id is None)
        app.close()
        left = ["own", "asked"] if given in kept else ["asked"]
        assert (names(Spool(folder)), arrived()) == (left, [])
        assert Installation(folder).id == (code if given in kept else None)
        choice = YES if given in kept else app.keeper.snapshot().state[TelemetryState]
        app = App(folder, started(choice, None, "3", Installation(folder).since))
        assert until(lambda: "asked" in arrived())
        app.close()
        assert arrived() == left
        Answering.received.clear()
    put(tmp_path / "no code", "own", "0" * 32)
    App(tmp_path / "no code", no[0], "2").close()
    assert names(Spool(tmp_path / "no code")) == []


def test_the_sender_has_the_saved_choice_before_it_follows_the_state() -> None:
    beside = MagicMock()
    stop = start.start(beside.keeper, start.Beside(beside.sender, None))
    assert stop is beside.sender.stop
    start.start(beside.keeper, start.Beside(beside.sender, beside.listener))()
    calls = [name for name, *_ in beside.mock_calls]
    assert calls.index("sender.start") < calls.index("keeper.subscribe")
    assert calls[-2:] == ["sender.stop", "listener.limits.close"]
    assert run.taking_back == [beside.sender.take_back_code]
    start.start(beside.keeper, None)
    assert run.taking_back == []
