import json
import threading
from collections.abc import Callable
from datetime import datetime
from functools import partial
from itertools import accumulate, starmap
from pathlib import Path
from time import monotonic
from typing import Any, override

import pytest

from ritmelli.kernel.codec import Json
from ritmelli.reports import sender
from ritmelli.reports.allowlist import Kept
from ritmelli.reports.post import Answer, Server, Withdrawn
from ritmelli.reports.report import Report
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender import Sender
from ritmelli.reports.spool import Spool
from ritmelli.reports.spool_test import names, refuse

NOW = 1_750_000_000.0
TAKEN = Answer(200, 0.0)
OFFLINE = Answer(None, 0.0)


def nothing() -> None: ...


class Run(Server, threading.Event):
    """Gives its answers in order, and only the sleeps of the sender move its clock. In
    each sleep the next of `meanwhile` happens, and with none left the sender stops."""

    def __init__(self, patch: pytest.MonkeyPatch, root: Path, *answers: Answer) -> None:
        threading.Event.__init__(self)
        self.spool, self.answers = Spool(root), [*answers]
        self.passed, self.posted = 0.0, list[tuple[float, str]]()
        self.on_post, self.meanwhile = nothing, list[Callable[[], None]]()
        self.may: Callable[[Report], bool] = lambda _: True

        class Inline(threading.Thread):
            start = threading.Thread.run

        patch.setattr(sender, "Event", lambda: self)
        patch.setattr(sender, "Thread", Inline)
        patch.setattr(sender, "monotonic", lambda: self.passed)
        patch.setattr(sender, "time", lambda: NOW + self.passed)
        self.sender = Sender(self.spool, self, lambda each: self.may(each))

    @override
    def wait(self, timeout: float | None = None) -> bool:
        assert timeout is not None
        if timeout > 0:
            (self.meanwhile.pop(0) if self.meanwhile else self.sender.stop)()
            self.passed += 0 if self.is_set() else timeout
        return True

    @override
    def post(self, envelope: bytes, may: Callable[[], bool] | None = None) -> Answer:
        if may is None or not may():
            raise Withdrawn
        head = json.loads(envelope.split(b"\n")[0])
        sent_at = datetime.fromisoformat(head["sent_at"]).timestamp()
        self.posted.append((sent_at - NOW, head["event_id"]))
        self.on_post()
        return self.answers.pop(0)

    def put(self, *ids: str, **more: Json) -> None:
        assert all(self.spool.put(REPORT | {"id": each} | more) for each in ids)

    def arrive(self, each: str) -> None:
        self.put(each)
        self.sender.wake()


def test_a_report_leaves_once_after_waits_that_grow_with_each_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    failed = [OFFLINE, Answer(500, 0.0), Answer(302, 0.0), OFFLINE, Answer(503, 0.0)]
    run = Run(monkeypatch, tmp_path, *failed, Answer(202, 0.0), OFFLINE, TAKEN)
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


def test_the_wait_the_server_asks_for_holds_up_to_a_limit_whatever_wakes_the_sender(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = [(429, 0.5), (429, 200_000.0), (429, 0.0), (503, 10.0), (503, 2700.0)]
    run = Run(monkeypatch, tmp_path, *starmap(Answer, asked), Answer(200, 3600), TAKEN)
    run.meanwhile = [partial(run.arrive, "b"), *[nothing] * 17]
    run.put("a")
    run.sender.start()
    first, second, *_ = sender.RETRIES
    of_a = [*accumulate((0, 0.5, sender.LONGEST_ASKED, first, second, 2700))]
    assert run.posted == [*[(at, "a") for at in of_a], (of_a[-1] + 3600, "b")]


def test_a_refused_key_ends_the_posts_of_this_run_and_what_is_never_taken_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gone: list[str] = []

    def may(report: Report) -> bool:
        if len(run.posted) == 3 and not gone:
            raise KeyError("telemetry")
        return report.id not in gone

    for status in (401, 403):
        gone.clear()
        answers = [Answer(each, 0.0) for each in (400, 413, status)]
        run = Run(monkeypatch, tmp_path, *answers)
        run.may, run.meanwhile = may, [partial(gone.append, "d"), *[nothing] * 13]
        run.put("a", "b", "c", "d")
        run.sender.start()
        assert run.posted == [(0, "a"), (0, "b"), (0, "c")]
        assert names(Spool(tmp_path)) == ["c"]
        run = Run(monkeypatch, tmp_path, TAKEN)
        run.sender.start()
        assert (run.posted, names(Spool(tmp_path))) == ([(0, "c")], [])


def test_a_no_counts_from_the_next_report_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    gone, asked, envelope = list[str](), list[str](), Report.envelope

    def may(report: Report) -> bool:
        asked.append(report.id)
        run.sender.wake()
        if report.id == "b":
            gone.extend(["a", "b"])
        return report.id not in gone and asked[-2:] != ["e", "e"]

    def no_and_close(report: Report, now: float) -> bytes:
        if report.id == "f":
            gone.append("f")
            run.sender.stop()
        return envelope(report, now)

    monkeypatch.setattr(Report, "envelope", no_and_close)
    run = Run(monkeypatch, tmp_path, TAKEN)
    run.may, run.on_post = may, lambda: gone.extend(["d", asked[-1]])
    run.put("a", "b", "c", "d", "e", "f", "g")
    run.sender.start()
    assert (run.posted, names(Spool(tmp_path))) == ([(0, "c")], ["g"])
    assert (asked.count("a"), asked.count("f"), recorded) == (2, 5, [])


def test_stop_leaves_a_hung_server_behind_and_the_next_run_sends_what_stayed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked, let_go = threading.Event(), threading.Event()

    def hung(*_: object) -> Answer:
        asked.set()
        let_go.wait()
        return OFFLINE

    monkeypatch.setattr(Server, "post", hung)
    spool, before = Spool(tmp_path), set(threading.enumerate())
    assert spool.put(REPORT)
    stuck = Sender(spool, Server("https://key@example.com/1"), lambda _: True)
    stuck.start()
    [thread] = set(threading.enumerate()) - before
    assert (thread.name, thread.daemon) == (sender.NAME, True)
    assert asked.wait(1)
    began = monotonic()
    stuck.stop()
    assert monotonic() - began < 1
    let_go.set()
    thread.join(1)
    assert not thread.is_alive()
    run = Run(monkeypatch, tmp_path, TAKEN)
    run.sender.start()
    assert (run.posted, names(Spool(tmp_path))) == ([(0, REPORT["id"])], [])


def test_an_error_is_told_and_what_the_disk_refuses_to_read_leaves_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    first, second, *_, last = sender.RETRIES

    def may(_: Report) -> bool:
        if run.passed == 0:
            raise KeyError("telemetry")
        return True

    def mistyped_proxy() -> None:
        if run.passed == first:
            raise ValueError("proxy URL with no authority")

    run = Run(monkeypatch, tmp_path, TAKEN)
    run.may, run.on_post = may, mistyped_proxy
    run.meanwhile = [nothing, run.sender.wake, nothing]
    run.put("newer", format=2)
    run.put("a")
    run.sender.start()
    assert run.posted == [(first, "a"), (first + second, "a")]
    assert names(Spool(tmp_path)) == []
    assert [Kept.of_record(x).fields["where"] for x in recorded] == [sender.NAME] * 2
    run = Run(monkeypatch, tmp_path, TAKEN)
    run.put("b")
    with monkeypatch.context() as disk:
        refuse(disk, "read_bytes", tmp_path / "waiting" / "b.json")
        run.meanwhile = [disk.undo]
        run.sender.start()
    assert run.posted == [(last, "b")]
