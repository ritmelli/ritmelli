import json
import ssl
import threading
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.kernel import Role, State
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper, Snapshot
from ritmelli.machine.build import Build
from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports import start
from ritmelli.reports.allowlist import Kept
from ritmelli.reports.destination import DSN
from ritmelli.reports.installation import Installation
from ritmelli.reports.outline import registry_with_contract
from ritmelli.reports.post_test import Answering
from ritmelli.reports.post_test import dsn as dsn
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender import NAME, Sender
from ritmelli.reports.spool import Spool

NOW = Build("0.900.2", "c2", "test")
DRAWN = uuid.UUID(int=1)


def sending() -> bool:
    return NAME in {each.name for each in threading.enumerate()}


def arrived(count: int) -> list[Any]:
    assert until(lambda: len(Answering.received) >= count)
    return [json.loads(body.split(b"\n")[2]) for *_, body in Answering.received]


def answer(keeper: Keeper, on: bool, text: str | None = "3") -> None:
    keeper.submit("telemetry", {"on": on, "text": text}, Role.PC, "").result(1)


class Pc:
    """The app opens and closes on one data folder, with no sound and no page, and with
    a fake server in place of Sentry."""

    def __init__(self, data: Path) -> None:
        self.reports = data / "reports"

    @contextmanager
    def opened(
        self, build: Build | Exception | None = NOW, shown: str | None = "3"
    ) -> Generator[Keeper]:
        """An exception in place of the build is what the read of its files raises."""
        registry, _ = registry_with_contract()
        keeper = Keeper(registry, executors("mock", EFFECT_PACKAGES), State())
        code, made = Installation(self.reports), Mock(side_effect=[build])
        begin = start.ready(keeper, self.reports, code, shown, made)
        assert not sending()
        keeper.start()
        stop = begin()
        try:
            yield keeper
        finally:
            keeper.stop()
            stop()
        assert until(lambda: not sending())

    def put(self, name: str, code: str | None = None) -> None:
        report = REPORT | {"id": name, "installation": code}
        assert Spool(self.reports).put(report)

    def waiting(self) -> list[str]:
        return [each.stem for each in (self.reports / "waiting").iterdir()]

    def code(self) -> str | None:
        return Installation(self.reports).id


@pytest.fixture
def pc(tmp_path: Path, dsn: str, monkeypatch: pytest.MonkeyPatch) -> Pc:
    monkeypatch.setitem(DSN, "test", dsn)
    monkeypatch.setattr(uuid, "uuid4", lambda: DRAWN)
    monkeypatch.setattr(Answering, "reply", b"HTTP/1.1 503 No\r\n\r\n")
    return Pc(tmp_path)


def test_with_an_older_text_or_from_the_source_nothing_starts_and_no_folder_is_made(
    pc: Pc, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    server = Mock()
    monkeypatch.setattr(start, "Server", server)
    for build, shown in ((NOW, "2"), (NOW, None), (None, "3")):
        with pc.opened(build, shown) as keeper:
            answer(keeper, True, shown)
            assert not sending()
    assert (server.called, pc.reports.exists(), recorded) == (False, False, [])


def test_the_certificates_and_the_tables_are_read_before_the_reports_start(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = list[object]()

    def of_steps(steps: Generator[dict[str, str]]) -> None:
        read.append([each["name"] for each in steps])

    def begun(*_: object) -> None:
        read.append("start")

    monkeypatch.setattr(start, "Server", read.append)
    monkeypatch.setattr(Kept, "of_steps", of_steps)
    monkeypatch.setattr(Sender, "start", begun)
    with pc.opened():
        pass
    commands = [*registry_with_contract()[0].commands]
    assert read == [commands, DSN["test"], "start"]


def test_a_report_leaves_only_after_a_yes_and_a_no_takes_it_back_with_the_code(
    pc: Pc,
) -> None:
    pc.put("unasked")
    with pc.opened() as keeper:
        assert until(lambda: pc.waiting() == [])
        pc.put("refused")
        answer(keeper, False)
        assert until(lambda: pc.waiting() == [])
        assert (Answering.received, pc.code()) == ([], None)
        pc.put("allowed", DRAWN.hex)
        answer(keeper, True)
        [event] = arrived(1)
        assert (event["event_id"], event["user"]["id"]) == ("allowed", DRAWN.hex)
        assert (pc.waiting(), pc.code()) == (["allowed"], DRAWN.hex)
        answer(keeper, False)
        assert until(lambda: (pc.waiting(), pc.code()) == ([], None))
    assert len(Answering.received) == 1


def test_a_choice_made_right_after_the_thread_started_counts(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Keeper.subscribe

    def late(
        keeper: Keeper, callback: Callable[[Snapshot], None], /
    ) -> Callable[[], None]:
        answer(keeper, True)
        return real(keeper, callback)

    monkeypatch.setattr(Keeper, "subscribe", late)
    with pc.opened():
        assert until(lambda: pc.code() == DRAWN.hex)


def test_an_error_as_the_reports_start_is_a_fault_and_the_app_goes_on(
    pc: Pc, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    def closes(build: Build | Exception = NOW) -> None:
        with pc.opened(build) as keeper:
            answer(keeper, True)
            assert not sending()

    closes(FileNotFoundError())
    for owner, name, error in (
        (start, "Server", ssl.SSLError()),
        (Sender, "start", RuntimeError()),
    ):
        with monkeypatch.context() as torn:
            torn.setattr(owner, name, Mock(side_effect=error))
            closes()
    told = [(each["where"], each["fault"]["type"]) for each in recorded]
    types = ("FileNotFoundError", "SSLError", "RuntimeError")
    assert told == [(NAME, each) for each in types]
