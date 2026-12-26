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
from ritmelli.machine.aftermath import crashes
from ritmelli.machine.aftermath.crashes import SETTLED_S, SLACK_S
from ritmelli.machine.aftermath.crashes_test import PC, T
from ritmelli.machine.aftermath.crashes_test import pc as pc
from ritmelli.machine.aftermath.readers import lines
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
    (pc.logs / COPY).write_bytes(copy)
    (pc.logs / FILE).write_bytes(late + analysis + changer)
    pc.turn()
    crashed = [
        (20, T - 4000, T - 3701, ("source", False)),
        (30, T - 3000, T - 2901, ("source", True)),
        (20, T - 2000, T - 1991, ("analysis", False)),
        (10, T - 1000 + SLACK_S, T - 901, ("voice_changer", False)),
        (10, T - 999.5 + SLACK_S, T - 901, ("app", True)),
        (10, T - 1100, T - 1000 - SLACK_S, ("voice_changer", False)),
        (10, T - 1100, T - 1000.5 - SLACK_S, ("app", True)),
    ]
    for pid, began, at, _ in crashed:
        pc.crash(f"{pid:x}", at, "ritmelli.exe", began=began)
    named = [(process, pid, opens) for pid, _, _, (process, opens) in crashed]
    assert pc.turn() == named


def test_a_crash_waits_a_while_for_the_line_of_a_child_and_holds_the_later_ones(
    pc: PC,
) -> None:
    pc.turn()
    pc.crash("1", pc.now, "audiodg.exe")
    pc.crash("2", pc.now, "ritmelli.exe", began=T)
    pc.crash("3", pc.now, "audiodg.exe")
    line = child(pc, "source", 2, T, pc.now + 0.3)
    assert pc.turn() == [("filter", 1, False)]
    pc.now += SETTLED_S - 0.5
    assert pc.turn() == []
    start = written({"kind": "start", "opens": False, "pid": 4}, T + 2)
    other = {**json.loads(line), "kind": "crash", "pid": 5}
    other["numbers"] = {"pid": 5, "seconds": 1}
    (pc.logs / FILE).write_bytes(line + start + written(other, T + 3))
    pc.crash("4", pc.now, "ritmelli.exe", began=T)
    named = [("source", 2, False), ("filter", 3, False), ("app", 4, True)]
    assert pc.turn() == named
    pc.crash("5", pc.now, "ritmelli.exe")
    assert pc.turn() == []
    pc.now += SETTLED_S
    assert pc.turn() == [("app", 5, True)]
    pc.crash("6", pc.now, "ritmelli.exe")
    pc.now -= SETTLED_S
    assert [pc.turn(), pc.turn()] == [[("app", 6, True)], []]


def test_a_crash_that_waits_with_no_bookmark_is_told_also_once_the_app_opened_again(
    pc: PC,
) -> None:
    def opened_after(began: float) -> None:
        pc.ran_before({"at": datetime.fromtimestamp(began, UTC).isoformat()}, began)

    crashed = pc.now
    for before in ((), (T - 1,), (T - 1, T)):
        pc.log.clear()
        pc.bookmark, pc.now = "null", crashed
        for at in before:
            pc.crash("1", at, "audiodg.exe")
        pc.crash("2", crashed, "ritmelli.exe")
        opened_after(T)
        assert pc.turn() == [("filter", 1, False)] * (T in before)
        pc.now += SETTLED_S
        opened_after(pc.now)
        assert [pc.turn(), pc.turn()] == [[("app", 2, True)], []], before


def test_the_journal_is_read_whole_also_when_its_file_turns_into_the_copy_meanwhile(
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
    pc.crash("1", T, "audiodg.exe")
    assert pc.turn() == [("filter", 1, False)]
    pc.crash("2", T, "ritmelli.exe", began=T - 9)
    with pytest.raises(OSError):
        pc.turn()
    assert pc.recorded == []
    (pc.logs / FILE).rmdir()
    line = child(pc, "source", 2, T - 9, T)
    deep = b'{"pid": ' + b"[" * 20_000 + b"\n"
    damaged = [b'{"pid": \xff}\n', deep, line.replace(b'Z"', b'0"')]
    (pc.logs / FILE).write_bytes(b"".join([*damaged, line]))
    assert pc.turn() == [("source", 2, False)]


def test_no_text_of_the_journal_gets_out(
    pc: PC, capsys: pytest.CaptureFixture[str]
) -> None:
    pc.turn()
    record = json.loads(child(pc, "source", 2, T - 9, T))
    torn = [{"process": each} for each in SECRETS] + [{"at": each} for each in SECRETS]
    told = b"".join(written(record, T, **each) for each in torn)
    (pc.logs / FILE).write_bytes(told)
    pc.crash("2", T, "ritmelli.exe", began=T - 9)
    assert pc.turn() == [("app", 2, True)]
    everything = f"{pc.recorded}{pc.bookmark}{capsys.readouterr()}"
    assert not [secret for secret in SECRETS if secret in everything]
