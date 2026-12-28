import json
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from threading import Event
from typing import LiteralString
from unittest.mock import Mock

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics.calls import Record, moment
from ritmelli.diagnostics.journal import FILE, journal
from ritmelli.machine.aftermath import crashes, start
from ritmelli.machine.aftermath.crashes_test import PC, T
from ritmelli.machine.aftermath.crashes_test import pc as pc
from ritmelli.machine.aftermath.readers import Opening, Stopped, lines, readers
from ritmelli.machine.protected_folder_test import SY
from ritmelli.ports.process.child import Child
from ritmelli.ports.process.child_exit_test import lived
from ritmelli.ports.process.dump_test import CURRENT, call
from ritmelli.reports.allowlist_test import SECRETS
from ritmelli.reports.compose_test import CONTEXT, on

COPY = f"{FILE}.previous"


def written(record: Record, at: float, /, **others: object) -> bytes:
    """The record as a line of the journal, told at that time."""
    return json.dumps(record | moment(at, 0) | others).encode() + b"\n"


def child(pc: PC, name: LiteralString, pid: int, seconds: float) -> Record:
    diagnostics.child(name, opens=True, seconds=seconds, exit=0xC0000005, pid=pid)
    return pc.recorded.pop()


def test_the_start_time_distinguishes_children_that_reuse_a_pid(pc: PC) -> None:
    copy = written(child(pc, "source", 20, 300), T - 3700)
    reused = written({"kind": "start", "pid": 20}, T - 4000.5)
    late = written(child(pc, "source", 30, 100), T - 2900, opens=False)
    analysis = written(child(pc, "analysis", 20, 10), T - 1990)
    changer = written(child(pc, "voice_changer", 10, 100), T - 900)
    source = written(child(pc, "source", 4000, 4), T + 120)
    app = written({"kind": "start", "pid": 4000}, T + 100.1)
    (pc.logs / COPY).write_bytes(copy)
    (pc.logs / FILE).write_bytes(reused + late + analysis + changer + source + app)
    pc.turn()
    crashed = [
        (20, T - 4000, T - 3701, ("source", False)),
        (30, T - 3000, T - 2901, ("source", True)),
        (20, T - 2000, T - 1991, ("analysis", False)),
        (10, T - 999, T - 901, ("voice_changer", False)),
        (10, T - 998.5, T - 901, ("app", True)),
        (10, T - 1100, T - 1001, ("voice_changer", False)),
        (10, T - 1100, T - 1001.5, ("app", True)),
        (4000, T + 100, T + 130, ("app", True)),
    ]
    for pid, began, at, _ in crashed:
        pc.crash(f"{pid:x}", at, "ritmelli.exe", began=began)
    named = [(process, pid, opens) for pid, _, _, (process, opens) in crashed]
    assert pc.turn() == named
    for ticks in ("f" * 300, "0x0"):
        pc.crash("a", T - 901, "ritmelli.exe", began=T - 1000)
        bad = pc.log[-1]
        pc.log[-1] = bad._replace(texts=(*bad.texts[:9], ticks, *bad.texts[10:]))
        assert pc.turn() == [("app", 10, True)]


def test_a_child_exit_and_its_windows_crash_open_one_report(pc: PC) -> None:
    error = "Windows fatal exception: access violation"
    stack = [error, CURRENT, call("app.py", "reads", 4)]
    cases: tuple[tuple[str, str, list[str], str], ...] = (
        ("--session", "session", [], "child"),
        ("--analyze", "analysis", [], "child"),
        ("--analyze", "analysis", stack, "fault"),
        ("--analyze", "analysis", [], "crash"),
    )
    for flag, process, output, kind in cases:
        pc.turn()
        proc = Mock(pid=40, stdout=[], stderr=[s.encode() for s in output])
        proc.poll.return_value = 0xC0000005
        running = Child(proc)
        if kind == "crash":
            running.cause = "late"
        opened = Mock(return_value=(proc, running))
        pc.patch.setattr("ritmelli.ports.process.child._open_with_programs", opened)
        lived([flag], lambda _: None)
        records = pc.recorded.copy()
        (pc.logs / FILE).write_bytes(b"".join(written(r, pc.now) for r in records))
        pc.crash("28", pc.now, "ritmelli.exe", began=T)
        assert pc.turn() == [(process, 40, kind == "crash")]
        [report] = [r for r in records + pc.recorded if r["opens"]]
        assert report["kind"] == kind
        assert on(pc.logs / process / kind).open(report, CONTEXT)


def test_a_wait_for_the_child_holds_later_crashes_even_at_the_limit(pc: PC) -> None:
    pc.patch.setattr(crashes, "MOST", 3)
    pc.turn()
    pc.crash("1", pc.now, "ritmelli.exe", account=SY)
    pc.crash("2", pc.now, "ritmelli.exe", began=T)
    pc.crash("3", pc.now, "audiodg.exe")
    ended = pc.now + 0.3
    line = written(child(pc, "source", 2, ended - T), ended)
    assert pc.turn() == [("system", 1, True)]
    pc.now += 59.5
    assert pc.turn() == []
    started = written({"kind": "start", "opens": False, "pid": 4}, T + 2)
    other = written(child(pc, "source", 5, 1), T + 3, kind="crash", pid=5)
    (pc.logs / FILE).write_bytes(line + started + other)
    pc.crash("4", pc.now, "ritmelli.exe", began=T)
    named = [("source", 2, False), ("filter", 3, False), ("app", 4, True)]
    assert pc.turn() == named
    pc.crash("5", pc.now, "ritmelli.exe")
    assert pc.turn() == []
    pc.now += 60
    assert pc.turn() == [("app", 5, True)]


def test_a_wait_without_a_bookmark_survives_a_restart(pc: PC) -> None:
    crashed = pc.now
    for older in ((), (T - 1,), (T, T - 1)):
        pc.log.clear()
        pc.bookmark, pc.now = "null", crashed
        for at in older:
            pc.crash("1", at, "audiodg.exe")
        pc.crash("2", crashed, "ritmelli.exe")
        pc.ran_before(moment(T, 0))
        assert pc.turn() == [("filter", 1, False)] * (T in older), older
        pc.now += 60
        pc.ran_before(moment(pc.now, 0), pc.now)
        pc.crash("3", T - 2, "audiodg.exe")
        named = [("app", 2, True), ("filter", 3, False)]
        assert [pc.turn(), pc.turn()] == [named, []], older


def test_a_short_read_can_stop_and_then_resume_during_rotation(pc: PC) -> None:
    def turned(file: Path, stopped: Event) -> Iterator[bytes]:
        yield from lines(file, stopped)
        if stopped is closing and phase in ("read", "resume"):
            stopped.set()
        elif live.exists():
            live.replace(pc.logs / COPY)

    def decide(*args: object) -> tuple[str, bool] | None:
        assert not closing.is_set()
        closing.set()
        return ("analysis", True) if phase == "match" else None

    def read(stopped: Event) -> list[tuple[str, bool]]:
        check = pytest.raises(Stopped) if stopped is closing else nullcontext()
        with journal(output, {}), check:
            start.Reading(output / start.FILE, Opening(pc.logs, stopped)).turn()
        records = map(json.loads, (output / FILE).read_bytes().splitlines())
        return [(r["process"], r["opens"]) for r in records if r["kind"] == "crash"]

    pc.patch.setattr(start, "readers", {"crashes": readers["crashes"]})
    pc.patch.setattr(crashes, "lines", turned)
    live = pc.logs / FILE
    app = written({"kind": "start", "pid": 1}, T)
    source = written(child(pc, "source", 2, 9), T)
    analysis = written(child(pc, "analysis", 4000, 5), T + 6, opens=False)
    for phase in ("read", "resume", "wait", "match"):
        output, closing, pc.now = pc.logs / phase, Event(), T + 50
        pc.log.clear()
        pc.ran_before(moment(T, 0))
        pc.crash("3", T - 1, "audiodg.exe")
        if phase in ("resume", "match"):
            read(Event())
        (pc.logs / COPY).write_bytes(b"")
        live.write_bytes(app + source + (b"" if phase == "wait" else analysis))
        if phase == "read":
            pc.crash("2", T, "ritmelli.exe", began=T - 9)
            pc.crash("1", T + 5, "ritmelli.exe", began=T)
            expected = [("source", False), ("app", True)]
        else:
            pc.crash("fa0", T + 5, "ritmelli.exe", began=T + 1)
            expected = [("app" if phase == "wait" else "analysis", True)]
        with pc.patch.context() as patch:
            patch.setattr(crashes, "_named", decide)
            assert read(closing) == []
        pc.ran_before(moment(pc.now, 0), pc.now)
        for pc.now in (T + 100, T + 200):
            assert read(Event()) == expected


def test_a_damaged_line_loses_only_itself_and_a_refused_journal_loses_no_crash(
    pc: PC, capsys: pytest.CaptureFixture[str]
) -> None:
    pc.turn()
    (pc.logs / FILE).mkdir()
    pc.crash("1", T - 100, "audiodg.exe")
    assert pc.turn() == [("filter", 1, False)]
    pc.crash("2", T, "ritmelli.exe", began=T - 9)
    with pytest.raises(OSError):
        pc.turn()
    assert pc.recorded == []
    pc.patch.setattr(start, "readers", {"crashes": readers["crashes"]})
    marks, opening = pc.logs / start.FILE, Opening(pc.logs, Event())
    pc.ran_before({}, T)
    start.Reading(marks, opening).turn()
    assert [r["where"] for r in pc.recorded] == ["aftermath.crashes"]
    (pc.logs / FILE).rmdir()
    line = written(child(pc, "source", 2, 9), T)
    deep = b'{"pid": ' + b"[" * 20_000 + b"\n"
    huge = written(json.loads(line), T, numbers={"pid": 2, "seconds": 10**400})
    damaged = [b'{"pid": \xff}\n', deep, huge, line.replace(b'Z"', b'0"')]
    damaged.extend(written(json.loads(line), T, process=s) for s in SECRETS)
    (pc.logs / FILE).write_bytes(b"".join([*damaged, line]))
    assert pc.turn() == [("source", 2, False)]
    everything = f"{pc.recorded}{pc.bookmark}{capsys.readouterr()}"
    assert not [secret for secret in SECRETS if secret in everything]
    pc.ran_before({}, pc.now)
    pc.recorded.clear()
    pc.crash("3", T - 101, "audiodg.exe")
    reopened = start.Reading(marks, opening)
    reopened.turn()
    reopened.turn()
    told = [(r["process"], r["numbers"]["pid"]) for r in pc.recorded]
    assert told == [("source", 2), ("filter", 3)]
