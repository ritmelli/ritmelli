import json
import threading
from collections.abc import Callable
from datetime import datetime
from functools import partial
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from typing import Any, override

import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel.codec import Json
from ritmelli.reports import sender
from ritmelli.reports.allowlist import Kept
from ritmelli.reports.installation import Installation
from ritmelli.reports.installation_test import YES
from ritmelli.reports.post import Answer, Server
from ritmelli.reports.report import Report
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender import Sender
from ritmelli.reports.spool import Spool
from ritmelli.reports.spool_test import names, refuse

NOW = 1_750_000_000.0
TAKEN = Answer(200, 0.0)
OFFLINE = Answer(None, 0.0)


def nothing() -> None: ...


def inline(target: Callable[[], None], **_: object) -> SimpleNamespace:
    return SimpleNamespace(start=target)


class Run(Server):
    """A server that gives its answers in order, and a clock that only the sleeps of the
    sender move. In each sleep the next of `meanwhile` happens, and with none left the
    sender stops."""

    def __init__(
        self,
        patch: pytest.MonkeyPatch,
        folder: Path,
        *answers: Answer,
        may: Callable[[Report], bool] = lambda _: True,
    ) -> None:
        super().__init__("https://key@example.com/1")
        self.spool, self.answers = Spool(folder), [*answers]
        self.passed = 0.0
        self.posted: list[tuple[float, str]] = []
        self.on_post: Callable[[], None] = nothing
        self.meanwhile: list[Callable[[], None]] = []
        run = self

        class Paced(threading.Event):
            @override
            def wait(self, timeout: float | None = None) -> bool:
                assert timeout is not None
                if timeout > 0:
                    (run.meanwhile.pop(0) if run.meanwhile else run.sender.stop)()
                    run.passed += 0 if self.is_set() else timeout
                return True

        patch.setattr(sender, "Event", Paced)
        patch.setattr(sender, "Thread", inline)
        patch.setattr(sender, "monotonic", lambda: self.passed)
        patch.setattr(sender, "time", lambda: NOW + self.passed)
        self.sender = Sender(self.spool, self, may)

    @override
    def post(self, envelope: bytes) -> Answer:
        head = json.loads(envelope.split(b"\n")[0])
        sent_at = datetime.fromisoformat(head["sent_at"]).timestamp()
        self.posted.append((sent_at - NOW, head["event_id"]))
        self.on_post()
        return self.answers.pop(0)

    def put(self, *ids: str, **more: Json) -> None:
        for each in ids:
            assert self.spool.put(REPORT | {"id": each} | more)

    def arrive(self, each: str) -> None:
        self.put(each)
        self.sender.wake()


def test_a_report_leaves_once_after_waits_that_grow_with_each_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    failed = [OFFLINE, Answer(500, 0.0), Answer(302, 0.0), OFFLINE, Answer(503, 0.0)]
    run = Run(monkeypatch, tmp_path, *failed, TAKEN, OFFLINE, TAKEN)
    run.meanwhile = [*[nothing] * 5, partial(run.arrive, "b"), nothing]
    run.put("a")
    run.sender.start()
    tried = [(at, "a") for at in (0, 60, 360, 2160, 9360, 16560)]
    assert run.posted == [*tried, (16560, "b"), (16620, "b")]
    assert run.passed == 16620
    times = {each.stem: each.stat().st_mtime for each in (tmp_path / "sent").iterdir()}
    assert times == {"1-a": NOW + 16560, "2-b": NOW + 16620}
    told = [(each["code"], each["opens"], each["numbers"]) for each in recorded]
    numbers = [{}, {"http": 500}, {"http": 302}, {}, {"http": 503}, {}]
    assert told == [("reports.refused", False, each) for each in numbers]


def test_the_wait_the_server_asks_for_holds_up_to_a_day_whatever_wakes_the_sender(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = [(429, 0.5), (429, 200_000.0), (429, 0.0), (503, 10.0), (503, 2700.0)]
    answers = [Answer(*each) for each in asked]
    run = Run(monkeypatch, tmp_path, *answers, Answer(200, 3600.0), TAKEN)
    run.meanwhile = [partial(run.arrive, "b"), *[nothing] * 17]
    run.put("a")
    run.sender.start()
    of_a = (0, 0.5, 86400.5, 86460.5, 86760.5, 89460.5)
    assert run.posted == [*[(at, "a") for at in of_a], (93060.5, "b")]


def test_a_refused_key_ends_the_posts_of_this_run_and_what_is_never_taken_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gone: list[str] = []
    for status in (401, 403):
        gone.clear()
        answers = [Answer(each, 0.0) for each in (400, 413, status)]
        run = Run(monkeypatch, tmp_path, *answers, may=lambda each: each.id not in gone)
        run.meanwhile = [partial(gone.append, "d"), run.sender.wake]
        run.put("a", "b", "c", "d")
        run.sender.start()
        assert run.posted == [(0, "a"), (0, "b"), (0, "c")]
        assert names(Spool(tmp_path)) == ["c"]
        run = Run(monkeypatch, tmp_path, TAKEN)
        run.sender.start()
        assert (run.posted, names(Spool(tmp_path))) == ([(0, "c")], [])


def test_a_no_or_another_code_counts_from_the_next_report_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    installation, choice = Installation(tmp_path), YES

    def may(report: Report) -> bool:
        return installation.may_leave(report, choice, "3")

    def turn_off() -> None:
        nonlocal choice
        choice = TelemetryState("off", "3")

    for first, posted in ((TAKEN, ["a", "alone"]), (OFFLINE, ["a"])):
        folder, choice = tmp_path / f"{first.status}", YES
        installation.draw()
        run = Run(monkeypatch, folder, first, OFFLINE, may=may)
        run.on_post = turn_off
        run.put("a", "b", installation=installation.id)
        run.put("alone", by_person=True, installation=None)
        run.put("asked", by_person=True, installation=installation.id)
        run.sender.start()
        assert [each for _, each in run.posted] == posted
        assert names(Spool(folder)) == ["alone"]
    choice = YES
    run = Run(monkeypatch, tmp_path, OFFLINE, may=may)
    run.meanwhile = [installation.draw]
    run.put("asked", by_person=True, installation=installation.id)
    run.sender.start()
    assert (run.posted, names(Spool(tmp_path))) == ([(0, "asked")], [])


def test_stop_leaves_a_hung_server_behind_and_the_next_run_sends_what_stayed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked, let_go = threading.Event(), threading.Event()

    class Hung(Server):
        @override
        def post(self, envelope: bytes) -> Answer:
            asked.set()
            let_go.wait()
            return OFFLINE

    spool, before = Spool(tmp_path), set(threading.enumerate())
    assert spool.put(REPORT)
    stuck = Sender(spool, Hung("https://key@example.com/1"), lambda _: True)
    stuck.start()
    [thread] = set(threading.enumerate()) - before
    assert (thread.name, thread.daemon) == ("ritmelli-reports", True)
    assert asked.wait(1)
    began = monotonic()
    stuck.stop()
    assert monotonic() - began < 1 and thread.is_alive()
    let_go.set()
    thread.join(1)
    assert not thread.is_alive()
    run = Run(monkeypatch, tmp_path, TAKEN)
    run.sender.start()
    assert (run.posted, names(Spool(tmp_path))) == ([(0, REPORT["id"])], [])


def test_an_error_is_told_and_what_the_disk_refuses_to_read_leaves_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    def may(_: Report) -> bool:
        if run.passed == 0:
            raise KeyError("telemetry")
        return True

    def mistyped_proxy() -> None:
        if run.passed == 60:
            raise ValueError("proxy URL with no authority")

    run = Run(monkeypatch, tmp_path, TAKEN, may=may)
    run.on_post = mistyped_proxy
    run.meanwhile = [nothing, run.sender.wake, nothing]
    run.put("newer", format=2)
    run.put("a")
    run.sender.start()
    assert (run.posted, names(Spool(tmp_path))) == ([(60, "a"), (360, "a")], [])
    places = [Kept.of_record(each).fields["where"] for each in recorded]
    assert places == ["ritmelli-reports"] * 2
    run = Run(monkeypatch, tmp_path, TAKEN)
    run.put("b")
    with monkeypatch.context() as disk:
        refuse(disk, "read_bytes", tmp_path / "waiting" / "b.json")
        run.meanwhile = [disk.undo]
        run.sender.start()
    assert run.posted == [(7200, "b")]
