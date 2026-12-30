import json
import ssl
import threading
from collections.abc import Callable
from pathlib import Path
from time import sleep
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel import Role, State
from ritmelli.kernel.codec import Json
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.build import Build
from ritmelli.reports import post, sender, start
from ritmelli.reports.destination import DSN
from ritmelli.reports.installation import Installation
from ritmelli.reports.installation_test import YES
from ritmelli.reports.outline import registry_with_contract
from ritmelli.reports.post_test import Answering
from ritmelli.reports.post_test import dsn as dsn
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender_test import NO
from ritmelli.reports.spool import Spool
from ritmelli.reports.spool_test import names

BUILT = Build("0.900.1", "c0", "test")


class App:
    """The keeper with the sender beside it, in the order the app starts and stops."""

    def __init__(
        self, folder: Path, telemetry: TelemetryState, shown: str | None = "3", /
    ) -> None:
        state = State().put(telemetry)
        mocks = executors("mock", EFFECT_PACKAGES)
        self.keeper = Keeper(registry_with_contract()[0], mocks, state)
        self.code = Installation(folder)
        made = start.ready(self.keeper, self.code, shown, folder)
        self.keeper.start()
        self.stop = start.start(self.keeper, made)

    def choose(self, *answers: bool) -> None:
        for on in answers:
            said: dict[str, Json] = {"on": on, "text": "3"}
            self.keeper.submit("telemetry", said, Role.PC, "").result()

    def close(self) -> None:
        self.keeper.stop()
        self.stop()


@pytest.fixture(autouse=True)
def built(dsn: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(DSN, "test", dsn)
    monkeypatch.setattr(start, "build", lambda: BUILT)


def arrived() -> list[str]:
    heads = [body.split(b"\n")[0] for *_, body in Answering.received]
    return [json.loads(each)["event_id"] for each in heads]


def until(done: Callable[[], bool]) -> None:
    while not done():
        sleep(0.01)


def put(folder: Path, name: str, code: str | None, **more: Json) -> None:
    assert Spool(folder).put(REPORT | {"id": name, "installation": code} | more)


def test_nothing_starts_from_the_source_or_before_a_text_that_says_the_reports_go_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    for made, shown in ((None, "3"), (BUILT, "2"), (BUILT, None)):
        monkeypatch.setattr(start, "build", Mock(return_value=made))
        before = set(threading.enumerate())
        app = App(tmp_path / "reports", TelemetryState(), shown)
        app.choose(True)
        opened = {each.name for each in set(threading.enumerate()) - before}
        assert opened and sender.NAME not in opened
        app.close()
    assert (recorded, [*tmp_path.iterdir()]) == ([], [])


def test_only_what_a_person_asked_for_leaves_before_a_yes_or_after_a_no(
    tmp_path: Path,
) -> None:
    Answering.reply = b"HTTP/1.1 200 OK\r\n\r\n"
    for n, choice in enumerate((TelemetryState(), NO)):
        folder = tmp_path / str(n)
        put(folder, "own", None)
        put(folder, f"asked {n}", None, by_person=True, opened=None)
        app = App(folder, choice)
        until(lambda n=n: len(arrived()) > n)
        app.close()
        assert "own" not in names(Spool(folder))
        assert not (folder / "installation.json").exists()
    assert arrived() == ["asked 0", "asked 1"]


def test_a_yes_sends_what_has_its_code_and_a_no_takes_it_back_though_a_yes_follows(
    tmp_path: Path,
) -> None:
    Answering.reply = b"HTTP/1.1 503 Service Unavailable\r\n\r\n"
    app = App(tmp_path, TelemetryState())
    app.choose(True)
    until(lambda: app.code.id is not None)
    app.close()
    code = Installation(tmp_path).id
    put(tmp_path, "own", code)
    app = App(tmp_path, YES)
    until(lambda: arrived() == ["own"])
    app.choose(False, True)
    until(lambda: app.code.id not in (None, code))
    app.close()
    assert (names(Spool(tmp_path)), len(arrived())) == ([], 1)
    assert Installation(tmp_path).id == app.code.id


def test_an_error_at_the_start_is_told_and_a_no_still_takes_back_what_has_the_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    broken = ((post, "tls", ssl.SSLError), (start, "build", UnicodeError))
    for module, name, error in (*broken, (sender, "Thread", RuntimeError)):
        folder = tmp_path / name
        Installation(folder).draw(lambda: True)
        code = Installation(folder).id
        put(folder, "own", code)
        with monkeypatch.context() as at_the_start:
            at_the_start.setattr(module, name, Mock(side_effect=error))
            app = App(folder, YES)
        assert names(Spool(folder)) == ["own"]
        app.choose(False, True)
        app.close()
        assert names(Spool(folder)) == [] and Installation(folder).id != code
    told = [(each["where"], each["fault"]["type"]) for each in recorded]
    types = ("SSLError", "UnicodeError", "RuntimeError")
    assert (told, arrived()) == ([(sender.NAME, each) for each in types], [])
