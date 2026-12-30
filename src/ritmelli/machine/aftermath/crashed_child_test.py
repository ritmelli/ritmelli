import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event

import pytest

from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.journal import FILE
from ritmelli.machine.aftermath import crashes, start
from ritmelli.machine.aftermath.crashes_test import NOW, PC, T
from ritmelli.machine.aftermath.crashes_test import pc as pc
from ritmelli.machine.aftermath.readers import Opening, Stopped, readers
from ritmelli.machine.protected_folder_test import APP
from ritmelli.ports.process.child_exit_test import CRASH, WORKS_ON, lived
from ritmelli.reports.allowlist_test import SECRETS


def write(pc: PC, *told: Record) -> None:
    with (pc.logs / FILE).open("a", encoding="utf-8") as journal:
        journal.writelines(f"{json.dumps(each)}\n" for each in told)


def began(pc: PC, pid: int, at: float) -> None:
    """The start line of a run of the app."""
    write(pc, {"kind": "start", **calls.moment(at, 0), "opens": False, "pid": pid})


def ended(
    pc: PC, process: str, pid: int, opened: float, at: float, **others: float
) -> None:
    """The line of a child that ended badly. Its Python stack has a line of its own, and
    that one opens the report."""
    numbers = {"exit": 0xC0000005, "pid": pid, **others, "seconds": at - opened}
    about = {"process": process, "kind": "child", "opens": False}
    write(pc, {**calls.moment(at, 0), **about, "numbers": numbers})


def crashed(
    pc: PC, pid: int, opened: float, at: float, name: str = "ritmelli.exe"
) -> None:
    """Windows logs when the process opened too, in units of 100 ns since 1601."""
    since = datetime.fromtimestamp(opened, UTC) - datetime(1601, 1, 1, tzinfo=UTC)
    pc.crash(hex(pid), at, name, opened=hex(since // timedelta(microseconds=1) * 10))


def set_clock(pc: PC, now: float) -> None:
    pc.patch.setattr(crashes.time, "time", lambda: now)


@pytest.mark.timeout(10)
def test_a_crash_is_told_as_the_child_it_was_and_opens_no_second_report(
    pc: PC,
) -> None:
    pc.turn()
    children = ("source", "analysis", "voice_changer", "session")
    for pid, process in enumerate(children):
        ended(pc, process, pid, T - 9, T + 1)
        crashed(pc, pid, T - 9, T)
    (pc.logs / FILE).rename(pc.logs / f"{FILE}.previous")
    for pid, others in ((4, {"late": 1}), (5, {"frozen": 1}), (6, {"exit": 1})):
        ended(pc, "source", pid, T - 9, T + 1, **others)
        crashed(pc, pid, T - 9, T)
    reported = [(process, pid, False) for pid, process in enumerate(children)]
    assert pc.turn() == [*reported, *(("source", pid, True) for pid in (4, 5, 6))]

    child = lived([WORKS_ON, "--source"], lambda child: os.kill(child.pid, CRASH))
    write(pc, pc.recorded[-1])
    crashed(pc, child.pid, NOW - 60, NOW)
    assert pc.turn() == [("source", child.pid, False)]


def test_a_pid_that_windows_gave_again_names_no_other_process(pc: PC) -> None:
    def told(opened: float, at: float) -> tuple[str, int, bool]:
        crashed(pc, 4000, opened, at)
        [crash] = pc.turn()
        return crash

    pc.turn()
    app, child = ("app", 4000, True), ("analysis", 4000, False)
    ended(pc, "analysis", 4000, T - 100, T - 96)
    assert [told(T - 99, T - 80), told(T - 98.5, T - 80)] == [child, app]
    assert [told(T - 200, T - 101), told(T - 200, T - 101.5)] == [child, app]
    crashed(pc, 4000, T - 100, T - 80, "audiodg.exe")
    pc.crash(hex(4000), T - 80, "ritmelli.exe")
    assert pc.turn() == [("filter", 4000, False), app]

    began(pc, 4000, T - 115.9)
    assert told(T - 116, T - 86) == app
    (pc.logs / FILE).unlink()
    began(pc, 4000, T - 115.9)
    ended(pc, "analysis", 4000, T - 100, T - 96)
    assert told(T - 116, T - 86) == app


def test_a_crash_of_the_last_minute_waits_for_its_line_and_holds_the_ones_after_it(
    pc: PC,
) -> None:
    pc.turn()
    for pid in (1, 3):
        ended(pc, "source", pid, T - 9, T)
    for pid, at in enumerate((NOW - 30, NOW - 59.5, T, NOW - 59.5), 1):
        crashed(pc, pid, T - 9, at)
    crashed(pc, 5, T, T, "audiodg.exe")
    assert [pc.turn(), pc.turn()] == [[("source", 1, False)], []]
    began(pc, 2, T - 5)
    assert [pc.turn(), pc.turn()] == [[("app", 2, True), ("source", 3, False)], []]
    set_clock(pc, NOW + 0.5)
    assert [pc.turn(), pc.turn()] == [[("app", 4, True), ("filter", 5, False)], []]
    crashed(pc, 6, T, NOW + 60)
    assert pc.turn() == []
    set_clock(pc, NOW)
    assert [pc.turn(), pc.turn()] == [[("app", 6, True)], []]


def test_with_no_bookmark_a_crash_is_told_once_though_the_app_closes_or_it_waits(
    pc: PC,
) -> None:
    def opens(before: float, now: float) -> Opening:
        """The app opens after a run that began at before and lived for 5 s."""
        pc.ran_before(calls.moment(before, 0), before + 5)
        set_clock(pc, now)
        return Opening(Path(APP), pc.logs, Event())

    pc.patch.setattr(start, "readers", {"crashes": readers["crashes"]})
    began(pc, 97, T)
    crashed(pc, 97, T, T + 5)
    file, opening = pc.logs / start.FILE, opens(T, T + 70)

    def closes(_line: bytes) -> None:
        opening.stopped.set()

    with pc.patch.context() as during, pytest.raises(Stopped):
        during.setattr(crashes, "_ran", closes)
        start.Reading(file, opening).turn()
    assert pc.recorded == []
    for before in (T + 50, T + 100, T + 150):
        start.Reading(file, opens(before, before + 70)).turn()
    assert [(r["kind"], r["numbers"]["pid"]) for r in pc.recorded] == [("crash", 97)]

    pc.log.clear()
    crashed(pc, 1, T - 99, T - 90)
    crashed(pc, 98, T, T + 5)
    opens(T, T + 30)
    assert pc.turn() == []
    opens(T + 50, T + 120)
    assert [pc.turn(), pc.turn()] == [[("app", 98, True)], []]


def test_a_journal_that_cannot_be_read_holds_back_the_crashes_it_can_name(
    pc: PC,
) -> None:
    pc.turn()
    (pc.logs / FILE).mkdir()
    crashed(pc, 1, T, T, "audiodg.exe")
    assert pc.turn() == [("filter", 1, False)]
    crashed(pc, 2, T, T)
    crashed(pc, 3, T, T, "audiodg.exe")
    with pytest.raises(OSError):
        pc.turn()
    assert pc.recorded == []
    (pc.logs / FILE).rmdir()
    assert [pc.turn(), pc.turn()] == [[("app", 2, True), ("filter", 3, False)], []]


def test_a_damaged_line_names_nothing_and_no_text_of_the_journal_gets_out(
    pc: PC, capsys: pytest.CaptureFixture[str]
) -> None:
    pc.turn()
    for secret in SECRETS:
        ended(pc, secret, 1, T, T)
    write(pc, {"at": "2026-12-26T05:40:00", "pid": 1}, {"at": "x", "pid": 1})
    with (pc.logs / FILE).open("ab") as journal:
        journal.write(b'{"at": "2026-12-26T05:40:00Z", "pid": 1\n')
    crashed(pc, 1, T, T)
    assert pc.turn() == [("app", 1, True)]
    everything = f"{pc.recorded}{pc.bookmark}{capsys.readouterr()}"
    assert not [secret for secret in SECRETS if secret in everything]
