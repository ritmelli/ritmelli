import json
import os
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime
from functools import partial
from itertools import accumulate, groupby, product, starmap
from pathlib import Path
from time import monotonic
from timeit import timeit
from typing import Any, override
from unittest.mock import Mock
from weakref import WeakValueDictionary

import pytest

from ritmelli.features.telemetry.state import TelemetryState as Choice
from ritmelli.kernel.codec import Json
from ritmelli.reports import sender, spool_test
from ritmelli.reports.allowlist import Kept
from ritmelli.reports.consent import started
from ritmelli.reports.installation import Installation
from ritmelli.reports.installation_test import YES
from ritmelli.reports.post import Answer, Server, Withdrawn
from ritmelli.reports.report import Report
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender import Sender
from ritmelli.reports.spool import PAUSE, Spool
from ritmelli.reports.spool_test import names, refuse

NOW = 1_750_000_000.0
NO = Choice("off")
OLDER = Choice("on", "2")
TAKEN = Answer(200, 0.0)
OFFLINE = Answer(None, 0.0)


def nothing() -> None: ...


def followed_with_no_new_thread(app: Sender, *choices: Choice) -> None:
    with pytest.MonkeyPatch.context() as refused:
        refused.setattr(sender.Thread, "start", Mock(side_effect=RuntimeError))
        for each in choices:
            app.follow(each)


class Run(Server, threading.Event):
    """Gives its answers in order, and only the waits of the sender move its clock. In
    each wait the next of `meanwhile` happens, and with none left the sender stops.
    `rested` keeps its short rests, which move nothing."""

    def __init__(self, patch: pytest.MonkeyPatch, root: Path, *answers: Answer) -> None:
        threading.Event.__init__(self)
        self.spool, self.answers = Spool(root), [*answers]
        self.passed, self.posted = 0.0, list[tuple[float, str]]()
        self.on_post, self.meanwhile = nothing, list[Callable[[], None]]()
        self.on_connect, self.on_close, self.tries = nothing, nothing, 0
        self.code, self.choice, self.join = Installation(root), YES, Mock()
        self.root, self.rests = root, list[tuple[float, str | None]]()
        self.may: Callable[[Report], bool] = lambda _: True
        self.rested = list[float]()

        class Opening(Sender):
            @override
            def start(inner, telemetry: Choice | None = None, /) -> None:
                super().start(telemetry or self.choice)

        class Inline(threading.Thread):
            start = threading.Thread.run
            join = self.join

        patch.setattr(sender, "Event", lambda: self)
        patch.setattr(sender, "Thread", Inline)
        patch.setattr(sender, "sleep", self.rested.append)
        patch.setattr(sender, "monotonic", lambda: self.passed)
        patch.setattr(sender, "time", lambda: NOW + self.passed)
        self.open = partial(Opening, self.spool, self, self.code)
        self.sender = self.open("3", lambda x: self.may(x))

    @override
    def wait(self, timeout: float | None = None) -> bool:
        assert timeout is not None
        if timeout > 0:
            self.rests.append((self.passed, Installation(self.root).id))
            (self.meanwhile.pop(0) if self.meanwhile else self.sender.stop)()
            self.passed += 0 if self.is_set() else timeout
        return True

    @override
    def post(self, envelope: bytes, may: Callable[[], bool] | None = None) -> Answer:
        self.tries += 1
        self.on_connect()
        if may is None or not may():
            self.on_close()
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

    def choose(self, *choices: Choice) -> None:
        for self.choice in choices:
            followed_with_no_new_thread(self.sender, self.choice)


def test_a_report_leaves_once_after_waits_that_grow_with_each_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[dict[str, Any]]
) -> None:
    failed = [OFFLINE, Answer(500, 0.0), Answer(302, 0.0), OFFLINE, Answer(503, 0.0)]
    run = Run(monkeypatch, tmp_path, *failed, Answer(202, 0.0), OFFLINE, TAKEN)
    run.meanwhile = [*[nothing] * 5, partial(run.arrive, "b"), nothing]
    run.meanwhile[0] = partial(run.choose, OLDER)
    run.meanwhile.append(partial(run.choose, YES))
    run.code.draw(lambda: True)
    code, run.choice = run.code.id, OLDER
    run.put("a")
    run.sender.start()
    assert {kept for _, kept in run.rests[:-1]} == {code}
    assert Installation(tmp_path).id not in (code, None)
    tried = [(at, "a") for at in (0, 60, 360, 2160, 9360, 16560)]
    assert run.posted == [*tried, (16560, "b"), (16620, "b")]
    assert run.passed == 16620
    times = {each.stem: each.stat().st_mtime for each in (tmp_path / "sent").iterdir()}
    assert times == {"1-a": NOW + 16560, "2-b": NOW + 16620}
    told = [(each["code"], each["opens"], each["numbers"]) for each in recorded]
    numbers = [{}, {"http": 500}, {"http": 302}, {}, {"http": 503}, {}]
    assert told == [("reports.refused", False, each) for each in numbers]
    monkeypatch.setattr("ritmelli.reports.spool.MOST_WAITING", 2)
    full = Run(monkeypatch, tmp_path / "full", TAKEN, TAKEN)
    full.put("asked", by_person=True)
    full.put("other")
    full.sender.start()
    assert full.posted == [(0, "asked"), (0, "other")]


def test_the_wait_the_server_asks_for_holds_up_to_a_limit_whatever_wakes_the_sender(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for text, shown in (("2", "3"), ("2", "2"), ("3", "2"), ("3", None), ("4", "3")):
        run, saved = Run(monkeypatch, tmp_path), Choice("on", text)
        run.sender = run.open(shown, run.may)
        run.sender.start(saved)
        assert (reopened := Installation(tmp_path)).id is None and run.code.id is None
        assert saved == OLDER or started(saved, None, text, reopened.since) == Choice()
    lookup = partial(chosen, tmp_path / "4", "connects", YES, only="d", v="4")
    run, (old,) = lookup()
    assert (run.tries, run.posted, run.rests) == (2, [(0, "d")], [(0, old)])
    run, (old,) = lookup(Choice("on", "4"))
    assert run.tries == 1 and not run.posted and run.code.id not in (None, old)
    (run := Run(monkeypatch, tmp_path)).code.draw(lambda: True)
    old, run.sender = run.code.id, run.open("2", run.may)
    run.meanwhile = [partial(run.choose, OLDER), partial(run.choose, YES)]
    run.sender.start()
    reopened = Installation(tmp_path)
    assert reopened.id == old and started(YES, None, "3", reopened.since) == YES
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
    asked, rested = list[int](), list[tuple[int, int]]()
    noted: list[Json] = [{"kind": "stall", "process": "app", "stacks": [[]]}]
    envelope = Report.envelope

    def may(report: Report) -> bool:
        asked.append(len(run.rested))
        if report.steps or report.noted or report.opened:
            whole.append(report.id)
        if not run.tries:
            decoded[report.id] = report
            if report.id == "d":
                held.extend(decoded)
        if len(run.posted) == 3 and not gone:
            raise KeyError("telemetry")
        return report.id not in gone

    def readied(report: Report, now: float) -> bytes:
        rested.append((asked[-1], len(run.rested)))
        return envelope(report, now)

    monkeypatch.setattr(Report, "envelope", readied)
    for status in (401, 403):
        gone.clear()
        rested.clear()
        decoded = WeakValueDictionary[str, Report]()
        held, whole = list[str](), list[str]()
        answers = [Answer(each, 0.0) for each in (400, 413, status)]
        run = Run(monkeypatch, tmp_path, *answers)
        run.may, run.meanwhile = may, [partial(gone.append, "d"), *[nothing] * 13]
        run.put("a", noted=noted)
        run.put("b", "c")
        run.put("d", noted=noted)
        run.sender.start()
        assert held == ["a", "d"]
        assert [each for each, _ in groupby(whole)] == ["a", "b", "c"]
        assert run.posted == [(0, "a"), (0, "b"), (0, "c")]
        assert (rested, {*run.rested}) == ([(10, 11), (17, 18), (22, 23)], {PAUSE})
        assert names(Spool(tmp_path)) == ["c"]
        run = Run(monkeypatch, tmp_path, TAKEN)
        run.sender.start()
        assert (run.posted, names(Spool(tmp_path))) == ([(0, "c")], [])


def chosen(
    root: Path, at: str, *said: Choice, fail: bool = False, only: str = "", v: str = "3"
) -> tuple[Run, set[str | None]]:
    real, asks = sender.disk.write, iter(("reads", "asks"))

    def write(path: Path, data: Json) -> None:
        real(path, data)
        pop("draws", nothing)()

    def may(report: Report) -> bool:
        leaves = run.code.may_leave(report, run.choice, v)
        if run.tries or report.id == (only or "a"):
            pop("answers" if run.tries else next(asks, ""), nothing)()
        return leaves

    def fill() -> None:
        codes.add(run.code.id)
        for each in only or ("cad" if at == "sleeps" or said == (NO,) else "adc"):
            code = None if each == "c" else run.code.id
            run.put(each, installation=code, by_person=each != "a", text=v)
        run.sender.wake()

    with pytest.MonkeyPatch.context() as patch:
        if fail:
            patch.setattr(Path, "unlink", spool_test.failed)
        run = Run(patch, root, TAKEN if only else OFFLINE, TAKEN)
        run.code.draw(lambda: True)
        codes, run.sender = {run.code.id}, run.open(v, may)
        pop = {at: partial(run.choose, *said)}.pop
        run.on_connect = lambda: pop("connects", nothing)()
        run.on_post = lambda: pop("posts", nothing)()
        patch.setattr(sender.disk, "write", write)
        if (earlier := Choice("on", "1") in said) or v == "4":
            run.choice = OLDER if earlier else Choice("on", v)
            run.on_close = partial(run.choose, OLDER) if earlier else nothing
            fill()
        else:
            run.put("left", installation=run.code.id)
            wait, run.choice = pop("sleeps", nothing), NO if at == "asks" else Choice()
            run.meanwhile = [partial(run.choose, YES), fill, wait, nothing]
        run.sender.start()
    return run, codes


def withdrawn(folder: Path, when: str, *said: Choice) -> None:
    def clear(*paths: object) -> None:
        if paths or (run.choice == YES and when == "clear"):
            once.undo()
            run.choose(*said)
        elif run.choice == YES:
            once.setattr(os if when == "truncate" else Path, when, clear)
        if not paths:
            Spool.clear(run.spool)

    def ask() -> None:
        assert run.choice == said[-1] and run.is_set()
        run.put("d", installation=run.code.id, by_person=True)

    with pytest.MonkeyPatch.context() as during, during.context() as once:
        run = Run(during, folder, Answer(503, 0.0), TAKEN, TAKEN)
        run.put("c", installation=None, by_person=True)
        once.setattr(run.spool, "clear", clear)
        run.may = lambda report: run.code.may_leave(report, run.choice, "3")
        run.choice, run.meanwhile = NO, [partial(run.choose, YES), ask, nothing]
        during.setattr(uuid, "uuid4", draw := Mock(wraps=uuid.uuid4))
        during.setattr(sender.disk, "write", write := Mock(wraps=sender.disk.write))
        run.sender.start(NO)
    assert draw.call_count == write.call_count == int(YES in said)
    assert run.posted == [(0, "c"), *product(sender.RETRIES[:1], "cd")]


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
    whens = ("asks", "connects", "answers", "draws", "posts", "sleeps", "sleeps")
    seq, off = ((NO, YES), (OLDER, YES), (NO,)) * 2, Choice("off", "3")
    scan = (("reads", (NO, YES)), ("reads", (off, YES)), ("reads", (off,)))
    for n, (when, said) in enumerate((*scan, *zip(whens, (*seq, (off,)), strict=True))):
        run, codes = chosen(tmp_path / str(n), when, *said, fail=when in whens[1::2])
        first = "a" if when == "posts" else "c"
        assert run.posted == [(0, first), (sender.RETRIES[0], "c")]
        assert (run.tries, len(recorded)) == (2 + (when in whens[1:3]), n + 1)
        assert run.rests[0] == (0, None) and len(codes) == 2
        assert when != "sleeps" or run.rests[3] == (0, None)
        assert codes.isdisjoint((run.rests[3][1], after := Installation(run.root).id))
        assert run.code.id == after and (after is None) == (said[-1].choice == "off")
    single = (("a", (OLDER,)), ("b", (Choice("on", "1"), OLDER)), ("c", (NO, YES)))
    for each, said in (*single, ("d", (OLDER,)), ("e", (Choice("on", "1"),))):
        when = "answers" if each == "a" else "connects"
        for at in ("asks", when) if each in ("b", "c") else (when,):
            run, _ = chosen(tmp_path / at / each, at, *said, only=each)
            assert run.tries == (2 if at == "connects" else 1)
            assert (run.posted, names(run.spool)) == ([(0, each)] * (each != "a"), [])
    for last, when in product((NO, OLDER), ("clear", "truncate", "unlink")):
        withdrawn(tmp_path / f"{when}-{last.choice}", when, last)
    withdrawn(tmp_path / "again", "truncate", NO, YES)


def closed(patch: pytest.MonkeyPatch, folder: Path, http: Server) -> None:
    def held(*paths: Path) -> None:
        asked.set()
        let_go.wait()
        swap(*paths)
        swapped.set()

    class Gap:
        def __enter__(self) -> None:
            if early and not asked.is_set():
                asked.set()
                let_go.wait()
            if lock.locked() and tries > 1:
                let_go.set()
            lock.acquire()

        def __exit__(self, *_: object) -> None:
            lock.release()
            (left if let_go.is_set() else let_go).set()
            left.wait()

    lock, swap, before = threading.Lock(), os.replace, set(threading.enumerate())
    cases = product((True, False), (NO, YES), (sender.disk.TRIES,))
    for early, last, tries in ((False, NO, 1), *cases):
        asked, let_go, swapped, left = (threading.Event() for _ in range(4))
        with patch.context() as now, ThreadPoolExecutor(1) as caller:
            now.setattr(sender.disk, "TRIES", tries)
            now.setattr(os, "replace", held)
            now.setattr(sender, "Lock", Gap)
            app = Sender(Spool(folder), http, Installation(folder), "3", lambda _: True)
            app.start(YES)
            try:
                try:
                    assert asked.wait(5)
                    followed_with_no_new_thread(app, last)
                finally:
                    elapsed = caller.submit(timeit, app.stop, number=1)
                assert elapsed.result(3) < 1 and (not early or left.is_set())
                assert swapped.is_set() == (not early and tries > 1)
            finally:
                let_go.set()
                caller.shutdown()
                for thread in set(threading.enumerate()) - before:
                    assert (thread.name, thread.daemon) == (sender.NAME, True)
                    thread.join()
        assert swapped.is_set() != early
        assert bool(Installation(folder).id) == (last == YES and not early)


def stopped_while_preparing(folder: Path, *, during_read: bool) -> None:
    def may(report: Report) -> bool:
        return run.code.may_leave(report, run.choice, "3")

    def pause(delay: float) -> None:
        if not run.rested and (during_read or checked.called):
            run.rested.append(delay)
            run.sender.stop()

    with pytest.MonkeyPatch.context() as patch:
        run = Run(patch, folder, TAKEN)
        run.code.draw(lambda: True)
        run.put("a", installation=run.code.id)
        run.may = checked = Mock(side_effect=may)
        patch.setattr(sender, "sleep", pause)
        run.sender.start()
        assert (run.tries, run.posted, names(run.spool)) == (0, [], ["a"])
        run = Run(patch, folder, TAKEN)
        run.may = may
        run.sender.start()
        assert (run.posted, names(run.spool)) == ([(0, "a")], [])


def stopped_with_no_new_thread(
    patch: pytest.MonkeyPatch, folder: Path, http: Server
) -> None:
    for shown, said in (("3", (NO,)), (None, (NO, YES))):
        Installation(folder).draw(lambda: True)
        app = Sender(Spool(folder), http, Installation(folder), shown, lambda _: True)
        followed_with_no_new_thread(app, *said)
        with patch.context() as refused:
            refused.setattr(threading.Thread, "start", Mock(side_effect=RuntimeError))
            app.stop()
        assert Installation(folder).id is None


def test_stop_leaves_a_hung_server_behind_and_the_next_run_sends_what_stayed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopped_while_preparing(tmp_path / "list", during_read=True)
    stopped_while_preparing(tmp_path / "envelope", during_read=False)
    server = Server("https://key@example.com/1")
    stopped_with_no_new_thread(monkeypatch, tmp_path / "refused", server)
    with monkeypatch.context() as start:
        for saved, asked in product((NO, Choice("off", "3")), (False, True)):
            (run := Run(start, tmp_path / "early")).code.draw(lambda: True)
            run.put("a", installation=run.code.id, by_person=asked)
            start.setattr(run.sender, "_run", run.sender.stop)
            run.sender.start(saved)
            run.join.assert_called_once_with(sender.disk.TRIES * sender.disk.STEP)
            assert Installation(run.root).id is None and not names(Spool(run.root))
    for said in ((), (YES,), (OLDER,), (Choice("on"),), (YES, NO, YES), (OLDER, YES)):
        with ExitStack() as cleanup:
            run = held_post(tmp_path, cleanup, server, *said)
    Sender(Spool(tmp_path), server, Installation(tmp_path), "3", lambda _: True).stop()
    assert Installation(tmp_path).id == run.code.id

    def closes() -> None:
        now.undo()
        assert (run.code.id is None) == (run.choice != OLDER)
        if run.choice == NO:
            assert Installation(tmp_path).id is None
            run.put("c", by_person=True, installation=None, opened=None)
            run.sender.wake()
        run.sender.stop()

    calls = ((os, "truncate"), (Path, "unlink"), (sender.disk, "write"))
    for said, refused in (((NO, YES), calls), ((OLDER,), ()), ((NO,), ())):
        Installation(tmp_path).draw(lambda: True)
        with monkeypatch.context() as now:
            run = Run(now, tmp_path, TAKEN)
            for owner, name in refused:
                now.setattr(owner, name, spool_test.failed)
            if said == (NO,):
                now.setattr(run.spool, "clear", closes)
            run.meanwhile = [partial(run.choose, *said), closes]
            run.sender.start()
        assert Installation(tmp_path).id is None
    assert (len(run.rests), run.posted, names(Spool(tmp_path))) == (1, [], ["c"])
    closed(monkeypatch, tmp_path / "write", server)


def held_post(tmp_path: Path, cleanup: ExitStack, http: Server, *said: Choice) -> Run:
    monkeypatch = cleanup.enter_context(pytest.MonkeyPatch.context())
    joining, (opened, *new) = cleanup.enter_context(ExitStack()), said or (YES,)
    asked, let_go = threading.Event(), threading.Event()

    class Worker(threading.Thread):
        def start(self) -> None:
            super().start()
            joining.callback(self.join)

    def hung(*_: object) -> Answer:
        asked.set()
        let_go.wait()
        return OFFLINE

    monkeypatch.setattr(sender, "Thread", Worker)
    monkeypatch.setattr(Server, "post", hung)
    spool, before = Spool(tmp_path), set(threading.enumerate())
    old = (saved := Installation(tmp_path)).id
    assert said or old is None
    assert spool.put(REPORT | {"installation": old, "by_person": True, "opened": None})
    stuck = Sender(spool, http, saved, "3", lambda r: saved.may_leave(r, opened, "3"))
    stuck.start(opened)
    cleanup.callback(let_go.set)
    stopping = cleanup.enter_context(ExitStack())
    stopping.callback(stuck.stop)
    [thread] = set(threading.enumerate()) - before
    assert (thread.name, thread.daemon) == (sender.NAME, True)
    assert asked.wait(1)
    followed_with_no_new_thread(stuck, *new)
    assert (code := old or saved.id) is not None and Installation(tmp_path).id == code
    began = monotonic()
    stopping.pop_all()
    stuck.stop()
    assert monotonic() - began < 1
    assert Installation(tmp_path).id == (None if new else code)
    let_go.set()
    thread.join(1)
    assert not thread.is_alive()
    run = Run(monkeypatch, tmp_path, TAKEN)
    run.choice = new[-1] if new else opened
    run.may = lambda report: run.code.may_leave(report, run.choice, "3")
    run.sender.start()
    assert run.code.id is not None and (run.code.id == code) == (not new)
    sent = [(0, REPORT["id"])] if not new or old is None else []
    assert (run.posted, names(Spool(tmp_path))) == (sent, [])
    return run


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
    run.code.forget()
    with monkeypatch.context() as disk:
        disk.setattr(sender.disk, "write", spool_test.failed)
        refuse(disk, "read_bytes", tmp_path / "waiting" / "b.json")
        run.meanwhile = [disk.undo]
        run.sender.start()
    assert run.posted == [(last, "b")]
    assert Installation(tmp_path).id is not None
    run.put("c")
    run.code.forget()
    with_no_server = Sender(run.spool, None, run.code, "3", run.may)
    run.meanwhile = [with_no_server.stop]
    with_no_server.start(YES)
    assert (names(run.spool), len(run.posted), len(recorded)) == (["c"], 1, 2)
    assert Installation(tmp_path).id is not None
