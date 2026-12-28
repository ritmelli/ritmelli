import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from typing import LiteralString

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.journal import FILE
from ritmelli.machine.aftermath import crashes, start
from ritmelli.machine.aftermath.crashes import SETTLED_S, SLACK_S
from ritmelli.machine.aftermath.crashes_test import PC, T
from ritmelli.machine.aftermath.crashes_test import pc as pc
from ritmelli.machine.aftermath.readers import Opening, lines, readers
from ritmelli.machine.protected_folder_test import SY
from ritmelli.reports.allowlist_test import SECRETS

COPY = f"{FILE}.previous"


def written(record: Record, at: float, /, **others: object) -> bytes:
    """The record as a line of the journal, told at that time."""
    time = datetime.fromtimestamp(at, UTC).isoformat(timespec="milliseconds")
    told = {**record, "at": time.replace("+00:00", "Z"), **others}
    return json.dumps(told).encode() + b"\n"


def child(
    pc: PC,
    process: LiteralString,
    pid: int,
    began: float,
    ended: float,
    *,
    opens: bool = True,
) -> bytes:
    numbers = {"exit": 0xC0000005, "pid": pid}
    diagnostics.child(process, opens=opens, seconds=ended - began, **numbers)
    return written(pc.recorded.pop(), ended)


def test_a_crash_is_of_the_child_that_began_with_its_pid_while_its_program_ran(
    pc: PC,
) -> None:
    copy = child(pc, "source", 20, T - 4000, T - 3700)
    late = child(pc, "source", 30, T - 3000, T - 2900, opens=False)
    analysis = child(pc, "analysis", 20, T - 2000, T - 1990)
    changer = child(pc, "voice_changer", 10, T - 1000, T - 900)
    session = child(pc, "session", 40, T - 800, T - 700)
    (pc.logs / COPY).write_bytes(copy)
    (pc.logs / FILE).write_bytes(late + analysis + changer + session)
    pc.turn()
    crashed = [
        (20, T - 4000, T - 3701, ("source", False)),
        (30, T - 3000, T - 2901, ("source", True)),
        (20, T - 2000, T - 1991, ("analysis", False)),
        (10, T - 1000 + SLACK_S, T - 901, ("voice_changer", False)),
        (10, T - 999.5 + SLACK_S, T - 901, ("app", True)),
        (10, T - 1100, T - 1000 - SLACK_S, ("voice_changer", False)),
        (10, T - 1100, T - 1000.5 - SLACK_S, ("app", True)),
        (40, T - 800, T - 701, ("session", False)),
    ]
    for pid, began, at, _ in crashed:
        pc.crash(f"{pid:x}", at, "ritmelli.exe", began=began)
    named = [(process, pid, opens) for pid, _, _, (process, opens) in crashed]
    assert pc.turn() == named
    pc.crash("28", T - 701, "ritmelli.exe", began=T - 800)
    bad = pc.log[-1]
    texts = (*bad.texts[:9], "f" * 300, *bad.texts[10:])
    pc.log[-1] = bad._replace(texts=texts)
    assert pc.turn() == [("app", 40, True)]


def test_a_crash_waits_a_while_for_the_line_of_a_child_and_holds_the_later_ones(
    pc: PC,
) -> None:
    pc.patch.setattr(crashes, "MOST", 3)
    pc.turn()
    pc.crash("1", pc.now, "ritmelli.exe", account=SY)
    pc.crash("2", pc.now, "ritmelli.exe", began=T)
    pc.crash("3", pc.now, "audiodg.exe")
    line = child(pc, "source", 2, T, pc.now + 0.3)
    assert pc.turn() == [("system", 1, True)]
    pc.now += SETTLED_S - 0.5
    assert pc.turn() == []
    started = written({"kind": "start", "opens": False, "pid": 4}, T + 2)
    other = {**json.loads(line), "kind": "crash", "pid": 5}
    other["numbers"] = {"pid": 5, "seconds": 1}
    (pc.logs / FILE).write_bytes(line + started + written(other, T + 3))
    pc.crash("4", pc.now, "ritmelli.exe", began=T)
    named = [("source", 2, False), ("filter", 3, False), ("app", 4, True)]
    assert pc.turn() == named
    pc.crash("5", pc.now, "ritmelli.exe")
    assert pc.turn() == []
    pc.now += SETTLED_S
    assert pc.turn() == [("app", 5, True)]


def test_a_crash_that_waits_with_no_bookmark_is_told_also_once_the_app_opened_again(
    pc: PC,
) -> None:
    def opened_after(began: float) -> None:
        pc.ran_before({"at": datetime.fromtimestamp(began, UTC).isoformat()}, began)

    crashed = pc.now
    for older in ((), (T - 1,), (T - 1, T)):
        pc.log.clear()
        pc.bookmark, pc.now = "null", crashed
        for at in older:
            pc.crash("1", at, "audiodg.exe")
        pc.crash("2", crashed, "ritmelli.exe")
        opened_after(T)
        assert pc.turn() == [("filter", 1, False)] * (T in older), older
        pc.now += SETTLED_S
        opened_after(pc.now)
        pc.crash("3", T - 2, "audiodg.exe")
        named = [("app", 2, True), ("filter", 3, False)]
        assert [pc.turn(), pc.turn()] == [named, []], older


def test_no_line_of_the_file_is_lost_when_the_journal_turns_it_into_the_copy_meanwhile(
    pc: PC,
) -> None:
    def turned(file: Path, stopped: Event) -> Iterator[bytes]:
        yield from lines(file, stopped)
        if (live := pc.logs / FILE).exists():
            live.replace(pc.logs / COPY)

    pc.turn()
    pc.patch.setattr(crashes, "lines", turned)
    (pc.logs / COPY).write_bytes(b"")
    (pc.logs / FILE).write_bytes(child(pc, "source", 2, T - 9, T))
    pc.crash("2", T, "ritmelli.exe", began=T - 9)
    assert pc.turn() == [("source", 2, False)]


def test_a_damaged_line_loses_only_itself_and_a_refused_journal_loses_no_crash(
    pc: PC,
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
    marks, opening = pc.logs / start.FILE, Opening(pc.logs, pc.logs, Event())
    pc.ran_before({}, T)
    start.Reading(marks, opening).turn()
    assert [r["where"] for r in pc.recorded] == ["aftermath.crashes"]
    (pc.logs / FILE).rmdir()
    line = child(pc, "source", 2, T - 9, T)
    deep = b'{"pid": ' + b"[" * 20_000 + b"\n"
    huge = written(json.loads(line), T, numbers={"pid": 2, "seconds": 10**400})
    damaged = [b'{"pid": \xff}\n', deep, huge, line.replace(b'Z"', b'0"')]
    (pc.logs / FILE).write_bytes(b"".join([*damaged, line]))
    assert pc.turn() == [("source", 2, False)]
    pc.ran_before({}, pc.now)
    pc.recorded.clear()
    reopened = start.Reading(marks, opening)
    reopened.turn()
    reopened.turn()
    assert [(r["process"], r["numbers"]["pid"]) for r in pc.recorded] == [("source", 2)]


def test_no_text_of_the_journal_gets_out(
    pc: PC, capsys: pytest.CaptureFixture[str]
) -> None:
    pc.turn()
    record = json.loads(child(pc, "source", 2, T - 9, T))
    told = b"".join(written(record, T, process=secret) for secret in SECRETS)
    (pc.logs / FILE).write_bytes(told)
    pc.crash("2", T, "ritmelli.exe", began=T - 9)
    assert pc.turn() == [("app", 2, True)]
    everything = f"{pc.recorded}{pc.bookmark}{capsys.readouterr()}"
    assert not [secret for secret in SECRETS if secret in everything]
