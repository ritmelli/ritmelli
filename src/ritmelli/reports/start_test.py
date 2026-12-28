import json
import socket
import ssl
import threading
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel import Role, State
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.build import Build
from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports import post, sender, start
from ritmelli.reports.installation import Installation
from ritmelli.reports.outline import registry_with_contract
from ritmelli.reports.post_test import Answering
from ritmelli.reports.post_test import dsn as dsn
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.spool import Spool

NOW = Build("0.900.2", "c2", "test")
DRAWN = uuid.UUID(int=1)


def after(
    patch: pytest.MonkeyPatch, owner: object, name: str, then: Callable[[], object]
) -> None:
    real = getattr(owner, name)

    def call(*given: Any) -> Any:
        result = real(*given)
        then()
        return result

    patch.setattr(owner, name, call)


def sending() -> bool:
    return sender.NAME in {each.name for each in threading.enumerate()}


def arrived(count: int) -> list[Any]:
    assert until(lambda: len(Answering.received) >= count)
    return [json.loads(body.split(b"\n")[2]) for *_, body in Answering.received]


def answer(keeper: Keeper, on: bool, text: str | None = "3") -> None:
    keeper.submit("telemetry", {"on": on, "text": text}, Role.PC, "").result(1)


class Pc:
    def __init__(self, data: Path) -> None:
        self.reports, self.choice = data / "reports", TelemetryState()

    @contextmanager
    def opened(
        self, build: Build | Exception | None = NOW, shown: str | None = "3"
    ) -> Generator[Keeper]:
        (registry, _), state = registry_with_contract(), State().put(self.choice)
        keeper = Keeper(registry, executors("mock", EFFECT_PACKAGES), state)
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

    def put(self, name: str, code: str | None = None, **more: Any) -> None:
        assert Spool(self.reports).put(dict(REPORT, id=name, installation=code, **more))

    def waiting(self) -> list[str]:
        return [each.stem for each in (self.reports / "waiting").iterdir()]

    def code(self) -> str | None:
        return Installation(self.reports).id


@pytest.fixture
def pc(tmp_path: Path, dsn: str, monkeypatch: pytest.MonkeyPatch) -> Pc:
    monkeypatch.setattr(start, "DSN", {"test": dsn, "production": f"{dsn}0"})
    monkeypatch.setattr(uuid, "uuid4", lambda: DRAWN)
    monkeypatch.setattr(Answering, "reply", b"HTTP/1.1 503 No\r\n\r\n")
    return Pc(tmp_path)


def test_with_an_older_text_or_from_the_source_nothing_starts_and_no_folder_is_made(
    pc: Pc, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    monkeypatch.setattr(start, "Server", server := Mock())
    for build, shown in ((NOW, "2"), (NOW, None), (None, "3")):
        with pc.opened(build, shown) as keeper:
            answer(keeper, True, shown)
            assert not sending()
    assert (server.called, pc.reports.exists(), recorded) == (False, False, [])


def test_a_report_leaves_only_after_a_yes_and_a_no_takes_it_back_with_the_code(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    after(monkeypatch, Installation, "draw", lambda: pc.put("allowed", pc.code()))
    pc.put("unasked")
    with pc.opened() as keeper:
        assert until(lambda: pc.waiting() == [])
        pc.put("refused")
        answer(keeper, False)
        assert until(lambda: pc.waiting() == [])
        assert (Answering.received, pc.code()) == ([], None)
        answer(keeper, True)
        [event] = arrived(1)
        assert (event["event_id"], event["user"]["id"]) == ("allowed", DRAWN.hex)
        pc.choice = keeper.snapshot().state[TelemetryState]
    lookup, resume = threading.Event(), threading.Event()
    with monkeypatch.context() as held:
        after(held, socket, "getaddrinfo", lookup.set)
        after(held, socket, "getaddrinfo", resume.wait)
        after(held, sender.Sender, "stop", resume.set)
        with pc.opened():
            assert lookup.wait(1)
        assert until(lambda: len(Answering.received) == 2)
        assert Answering.received.pop()[3] == b""
        assert pc.waiting() == ["allowed"]
    with pc.opened(NOW._replace(channel="production")) as keeper:
        assert arrived(2) == [event, event]
        assert (pc.waiting(), pc.code()) == (["allowed"], DRAWN.hex)
        answer(keeper, False)
        assert until(lambda: (pc.waiting(), pc.code()) == ([], None))
    paths = [to for to, *_ in Answering.received]
    assert paths == ["/api/4512/envelope/", "/api/45120/envelope/"]
    pc.choice = TelemetryState("off", "3")
    pc.put("automatic")
    pc.put("requested", by_person=True, opened=None)
    with pc.opened():
        [_, _, requested] = arrived(3)
        assert requested["event_id"] == "requested" and "user" not in requested
        assert pc.waiting() == ["requested"]


def test_an_error_as_the_reports_start_is_a_fault_and_a_no_before_a_yes_still_counts(
    pc: Pc, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    pc.choice, ran = TelemetryState("on", "3"), list[bool]()

    def answers(build: Build | Exception = NOW) -> None:
        Installation(pc.reports).draw(lambda: True)
        pc.put("held", DRAWN.hex)
        with pc.opened(build) as keeper:
            ran.append(sending())
            assert until(lambda: sum("code" in each for each in recorded) == sum(ran))
            answer(keeper, False)
            assert not ran[-1] or until(lambda: pc.waiting() == [])
            answer(keeper, True)
            assert not ran[-1] or until(lambda: pc.code() == DRAWN.hex)
        assert pc.waiting() == []
        assert pc.code() == (DRAWN.hex if ran[-1] else None)

    answers(FileNotFoundError())
    answers(UnicodeError())
    for owner, name, error in (
        (post, "tls", ssl.SSLError()),
        (sender, "Thread", RuntimeError()),
    ):
        with monkeypatch.context() as torn:
            torn.setattr(owner, name, broken := Mock(side_effect=error))
            answers()
            broken.assert_called_once()
    assert (ran, Answering.received) == ([True, True, True, False], [])
    faults = [each for each in recorded if each["kind"] == "fault"]
    told = [(each["where"], each["fault"]["type"]) for each in faults]
    assert told == [(sender.NAME, "SSLError"), (sender.NAME, "RuntimeError")]
