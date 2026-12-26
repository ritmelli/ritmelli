import threading
from pathlib import Path
from queue import SimpleQueue
from typing import override

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import calls, journal
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.journal_test import lines
from ritmelli.diagnostics.previous_run_test import Disk


def settle() -> None:
    """Waits until the journal has heard all that was told before."""
    heard = threading.Event()
    diagnostics.on_open(lambda _: heard.set())
    diagnostics.health("test.settled", opens=True)
    heard.wait()


def test_a_listener_first_gets_the_last_ones_and_neither_an_error_nor_the_disk_stops_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(journal, "FileIO", Disk)
    heard = list[float]()

    def hears(record: Record) -> None:
        heard.append(record["numbers"]["n"])
        record.clear()
        raise ValueError

    with journal.journal(tmp_path, {}):
        settle()
        monkeypatch.setattr(Disk, "full", True)
        for n in range(8):
            if n == 7:
                with monkeypatch.context() as crowded:
                    crowded.setattr(journal, "MOST_WAITING", 0)
                    for _ in range(2):
                        diagnostics.on_open(hears)
            diagnostics.reason("a.shelf", opens=True, n=n)
            diagnostics.health("a.wrong", opens=True, n=n)
        settle()
        assert diagnostics.counted() == {"a.shelf": (8, {"opens": 1, "n": 7})}
    assert heard == [*range(2, 7), *range(2, 7), 7, 7]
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
        diagnostics.health("a.wrong", opens=False, n=5)
        diagnostics.stall("stall.box", opens=False, thread=None, n=6)
        diagnostics.crash("app", None, opens=False)
        diagnostics.fault(KeyError(), "load", expected=True)
        calls.tell({"kind": "reason", "opens": False, "code": "a.with_no_numbers"})
        for http in (500, 403):
            diagnostics.child("ffmpeg", opens=False, seconds=1, http=http)
        settle()
        first = {
            "a.short": diagnostics.Counted(4, {"n": 3}),
            "a.wrong": (1, {"n": 5}),
            "stall.box": (1, {"n": 6}),
            "child.ffmpeg": (2, {"http": 403, "seconds": 1}),
        }
        diagnostics.counted()["a.short"].numbers.clear()
        assert diagnostics.counted() == first
        others = [f"a.n{n}" for n in range(197)]
        for code in (*others, "a.short"):
            calls.tell({"kind": "reason", "opens": False, "code": code, "numbers": {}})
        settle()
        assert [*diagnostics.counted()] == [*first, *others[:196]]
        assert diagnostics.counted()["a.short"] == (5, {})


def test_the_first_cause_told_is_the_end_and_with_no_journal_nothing_is_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered, leave = list[object](), threading.Event()

    class Seen(SimpleQueue[journal.Told | None]):
        @override
        def put(self, item: journal.Told | None, *_: object, **__: object) -> None:
            entered.append(item)
            super().put(item)

    def stuck(_: Record) -> None:
        leave.wait()

    with journal.journal(tmp_path, {}):
        pass
    monkeypatch.setattr(journal, "SimpleQueue", Seen)
    with journal.journal(tmp_path, {}):
        diagnostics.on_open(stuck)
        diagnostics.health("a.wrong", opens=True)
        diagnostics.ended("session")
        diagnostics.on_open(entered.append)
        leave.set()
    diagnostics.on_open(entered.append)
    diagnostics.ended("closed")
    assert (diagnostics.previous(), diagnostics.counted()) == (None, {})
    assert (len(entered), entered[-1]) == (4, None)
    [*_, start, _, end] = lines(tmp_path / journal.FILE)
    assert (start["kind"], end["cause"], end["lost"]) == ("start", "session", 0)
