import json
import os
import threading
from io import FileIO
from pathlib import Path
from typing import Any, override

import numpy as np
import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import calls, journal
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.journal_test import lines


class Disk(FileIO):
    """Full, it still takes what fits in the last block of the file: here, a byte."""

    full = False

    @override
    def write(self, line: Any, /) -> int:
        return super().write(line[:1] if self.full else line)


def settle() -> None:
    """Waits until the journal has heard all that was told before."""
    heard = threading.Event()
    diagnostics.on_open(lambda _: heard.set())
    diagnostics.stall("test.settled", opens=True, thread=None)
    heard.wait()


def test_the_next_run_reads_how_the_one_before_it_ended_and_its_last_records(
    tmp_path: Path,
) -> None:
    file = tmp_path / journal.FILE
    with journal.journal(tmp_path, {"version": "1.2.0"}):
        assert diagnostics.previous() is None
        for n in range(7):
            diagnostics.health("a.wrong", opens=True, n=n)
        for _ in range(1000):
            calls.tell({"kind": "step", "opens": False})
    [start, *told] = file.read_bytes().splitlines(keepends=True)
    [begun, *records] = lines(file)
    fits = next(n for n, _ in enumerate(told) if len(b"".join(told[n:])) <= 64 << 10)
    os.utime(file, (0, 500.5))
    with journal.journal(tmp_path, {}):
        before = diagnostics.previous()
    last, opened = tuple(records[fits:]), tuple(records[2:7])
    assert fits > 7 and before == diagnostics.Previous(
        start=begun, last_alive=500.5, cause="closed", last=last, opened=opened
    )
    for n in (0, 2):
        file.write_bytes(b"".join([start, *told[:n]]))
        assert (journal.previous_of(file) or ())[2:4] == (None, tuple(records[:n]))
    Path(f"{file}.previous").write_bytes(b"".join([start, *told[:-2]]))
    file.write_bytes(b"".join([start, *told[-2:]]))
    turned = journal.previous_of(file)
    assert turned and (turned.cause, turned.opened) == ("closed", opened)


def test_a_damaged_line_hides_no_other_and_a_run_goes_on_from_the_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, aside = (tmp_path / f"{journal.FILE}{end}" for end in ("", ".previous"))
    with journal.journal(tmp_path, {}):
        for n in range(3):
            diagnostics.health("a.wrong", opens=True, n=n)
    [start, *told] = file.read_bytes().splitlines(keepends=True)
    damaged = [b"\0" * 9, b'{"opens": true, "\xff', b"5", b"[" * 20_000]
    file.write_bytes(b"".join([start, *told[:3], *(b"%b\n" % d for d in damaged)]))
    whole = journal.previous_of(file)
    assert whole and [len(whole.last), len(whole.opened)] == [3, 3]
    file.write_bytes(start + told[2])
    for cut in (b"\n", b"", b"\n" + told[0][:-9]):
        aside.write_bytes(told[2] + start + told[0] + told[1][:-1] + cut)
        turned = journal.previous_of(file)
        assert turned and turned[2:] == whole[2:]
    for other in (b"", start.replace(b'"pid": ', b'"pid": 9')):
        aside.write_bytes(other + told[0])
        alone = journal.previous_of(file)
        assert alone and [*alone.last, *alone.opened] == [json.loads(told[2])] * 2
    aside.write_bytes(start + b"".join(told[:3]))
    os.utime(aside, (0, 500.5))
    for left in (b"", start + told[0] + start[:-9] + b"\n" + told[1]):
        file.write_bytes(left)
        assert journal.previous_of(file) is None
    file.unlink()
    file.mkdir()
    assert journal.previous_of(file) is None
    monkeypatch.setattr(Path, "open", aside.open)
    assert journal.previous_of(file) == whole._replace(last_alive=500.5)


def test_a_run_with_no_line_left_does_not_show_the_older_one_in_its_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(journal, "FileIO", Disk)
    file = tmp_path / journal.FILE
    journal.Journal(tmp_path, {}).end("closed")
    closed = file.read_bytes() * 2
    for left in (b"\0" * 9, closed[:9]):
        file.write_bytes(closed + left)
        assert journal.previous_of(file) is None
    file.write_bytes(closed[:-9])
    assert (journal.previous_of(file) or ())[2:4] == (None, ())
    monkeypatch.setattr(Disk, "full", True)
    made, before_the_end = journal.Journal(tmp_path, {}), list[bytes]()
    made.put(lambda: before_the_end.append(file.read_bytes()))
    made.end("closed")
    assert journal.previous_of(file) is None
    assert [*before_the_end, file.read_bytes()] == [closed.rpartition(b"\n{")[0]] * 2


def test_a_listener_first_gets_the_last_ones_and_neither_an_error_nor_the_disk_stops_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(journal, "FileIO", Disk)
    heard = list[float]()

    def hears(record: Record) -> None:
        heard.append(record["numbers"]["n"])
        record.clear()
        raise Exception

    with journal.journal(tmp_path, {}):
        settle()
        monkeypatch.setattr(Disk, "full", True)
        for n in range(9):
            if n == 7:
                with monkeypatch.context() as crowded:
                    crowded.setattr(journal, "MOST_WAITING", 0)
                    for _ in range(2):
                        diagnostics.on_open(hears)
            diagnostics.reason("a.short", n=n)
            diagnostics.health("a.wrong", opens=True, n=n)
        settle()
        assert diagnostics.counted() == {"a.short": (9, {"n": 8})}
    assert heard == [*[*range(7 - journal.MOST_OPENED, 7)] * 2, 7, 7, 8, 8]
    monkeypatch.setattr(Disk, "full", False)
    with journal.journal(tmp_path, {}):
        before = diagnostics.previous()
    assert before and [each["code"] for each in before.last] == ["test.settled"]


def test_what_opens_no_report_is_counted_by_its_code_with_the_numbers_of_the_last_one(
    tmp_path: Path,
) -> None:
    with journal.journal(tmp_path, {}):
        for n in range(4):
            diagnostics.reason("a.short", n=n)
        diagnostics.health("a.wrong", opens=True)
        wrong = {"opens": False, "code": "a.wrong", "numbers": {"n": np.float32(5)}}
        calls.tell({"kind": "health", **wrong})
        diagnostics.stall("stall.box", opens=False, thread=None, n=6)
        diagnostics.crash("app", None, opens=False)
        diagnostics.fault(KeyError(), "load", expected=True)
        calls.tell({"kind": "reason", "opens": False, "code": "a.with_no_numbers"})
        for http in (0, 500, 403):
            diagnostics.child("ffmpeg", opens=not http, seconds=1, http=http)
        settle()
        first = {
            "a.short": diagnostics.Counted(times=4, numbers={"n": 3}),
            "a.wrong": (1, {"n": 5}),
            "stall.box": (1, {"n": 6}),
            "child.ffmpeg": (2, {"http": 403, "seconds": 1}),
        }
        diagnostics.counted()["a.short"].numbers.clear()
        assert (diagnostics.previous(), diagnostics.counted()) == (None, first)
        assert json.dumps(diagnostics.counted()["a.wrong"]) == '[1, {"n": 5.0}]'
        others = [f"a.n{n}" for n in range(197)]
        for code in (*others, "a.short"):
            calls.tell({"kind": "reason", "opens": False, "code": code, "numbers": {}})
        assert any(len(diagnostics.counted()) > 20 for _ in range(10**7))
        settle()
        assert [*diagnostics.counted()] == [*first, *others[:-1]]
        assert diagnostics.counted()["a.short"] == (5, {})


def test_the_first_cause_told_is_the_end_and_a_slow_listener_holds_nobody(
    tmp_path: Path,
) -> None:
    inside, leave = threading.Semaphore(0), threading.Semaphore(0)
    in_time = list[bool]()

    def slow(_: Record) -> None:
        inside.release()
        in_time.append(leave.acquire(timeout=1))

    with journal.journal(tmp_path, {}):
        diagnostics.crash("app", None, opens=True)
        diagnostics.on_open(slow)
        inside.acquire()
        diagnostics.child("ffmpeg", opens=True, seconds=1)
        leave.release()
        inside.acquire()
        diagnostics.ended("session")
        diagnostics.ended("late")
        leave.release()
    diagnostics.on_open(slow)
    diagnostics.ended("closed")
    assert (diagnostics.previous(), diagnostics.counted()) == (None, {})
    [_, _, _, end] = lines(tmp_path / journal.FILE)
    assert (in_time, end["cause"], end["lost"]) == ([True, True], "session", 0)
    heard, session = list[Record](), journal.previous_of(tmp_path / journal.FILE)
    with pytest.raises(KeyError), journal.journal(tmp_path, {}):
        diagnostics.fault(KeyError(), "load")
        diagnostics.health("a.right", opens=False)
        diagnostics.on_open(heard.append)
        raise KeyError
    with journal.journal(tmp_path, {}):
        fault = diagnostics.previous()
    [second, late, _, live, _, third, _] = lines(tmp_path / journal.FILE)[4:]
    assert session and fault and [*fault.opened] == heard == [late, live]
    causes = [session.cause, second["previous"], fault.cause, third["previous"]]
    assert causes == ["session", "session", "fault", "fault"]
