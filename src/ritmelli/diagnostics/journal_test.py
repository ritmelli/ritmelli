import json
import os
import sys
import threading
import time
from collections.abc import Callable
from io import FileIO
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import journal
from ritmelli.diagnostics.calls import Record


def lines(file: Path, /) -> list[Record]:
    return [json.loads(line) for line in file.read_bytes().splitlines()]


def sized(size: int, /) -> Record:
    return {"pad": "x" * (size - len('{"pad": ""}\n'))}


def test_each_run_says_which_build_it_is_and_how_the_one_before_it_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pc = SimpleNamespace(platform_version=(10, 0, 26300))
    monkeypatch.setattr(sys, "getwindowsversion", lambda: pc, raising=False)
    build = {"version": "1.2.0", "commit": "0" * 40, "channel": "production"}
    file = tmp_path / journal.FILE
    file.write_bytes(b'{"kind": "\xffend", "cause": "x"')
    for system in ("win32", "linux"):
        monkeypatch.setattr(sys, "platform", system)
        journal.Journal(tmp_path, build).end("closed")
    killed, cut_in_half = b'{"kind": "end"', b'sed"'
    for last in (killed, cut_in_half):
        file.write_bytes(file.read_bytes().rpartition(last)[0])
        journal.Journal(tmp_path, build).end("closed")
    told = file.read_bytes().splitlines()
    starts = [json.loads(line) for line in told if line.startswith(b'{"kind": "start"')]
    for start in starts:
        del start["at"], start["up"]
    given = {"kind": "start", "opens": False, **build, "pid": os.getpid()}
    runs = [("10.0.26300", None), (None, "closed")]
    assert starts == [
        {**given, "windows": windows, "previous": previous}
        for windows, previous in [*runs, (None, None), (None, None)]
    ]


def test_a_stuck_disk_holds_the_close_for_a_while_and_a_full_queue_still_takes_the_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inside, leave = threading.Event(), threading.Event()
    slept, waited = list[float](), list[float | None]()
    join = threading.Thread.join

    def stuck() -> Record:
        inside.set()
        leave.wait()
        return {}

    def joined(_thread: threading.Thread, timeout: float | None = None) -> None:
        waited.append(timeout)

    monkeypatch.setattr(journal.time, "sleep", slept.append)
    monkeypatch.setattr(threading.Thread, "join", joined)
    made = journal.Journal(tmp_path, {})
    [writer] = [each for each in threading.enumerate() if each.name == "journal"]
    made.put(stuck)
    inside.wait()
    for _ in range(journal.MOST_WAITING + 2):
        made.put({})
    made.end("closed")
    leave.set()
    join(writer)
    assert (writer.daemon, waited, slept) == (True, [1.0], [0.002] * 251)
    [_, *told, end] = lines(tmp_path / journal.FILE)
    assert (len(told), end["cause"], end["lost"]) == (5001, "closed", 2)


def test_with_nothing_to_write_the_time_of_the_file_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock, renewed = [0.0], list[bool]()
    file = tmp_path / journal.FILE

    def goes_on_at_the_last_wait() -> float:
        now = clock[0]
        if now == 180.49:
            clock[0] = 180.5
        return now

    def at(now: float, /) -> Callable[[], Record]:
        def writes_nothing() -> Record:
            renewed.append(file.stat().st_mtime > 0)
            os.utime(file, (0, 0))
            clock[0] = now
            raise ValueError

        return writes_nothing

    monkeypatch.setattr(journal.time, "monotonic", goes_on_at_the_last_wait)
    made = journal.Journal(tmp_path, {})
    for now in (59.9, 60, 119.9, 120.5, 180.49):
        made.put(at(now))
    while clock[0] != 180.5 or not file.stat().st_mtime:
        time.sleep(0.005)
    made.end("closed")
    assert renewed == [True, False, True, False, True]


def test_a_full_file_goes_aside_as_the_only_copy_and_the_new_one_has_the_same_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full, files, copies = 2 << 20, list[FileIO](), list[bytes]()
    file = tmp_path / journal.FILE
    aside = tmp_path / f"{journal.FILE}.previous"

    def opened(path: Path, mode: str) -> FileIO:
        files.append(FileIO(path, mode))
        return files[-1]

    def fills() -> Record:
        copies.append(aside.read_bytes())
        return sized(full - file.stat().st_size)

    monkeypatch.setattr(journal, "FileIO", opened)
    file.write_bytes(b"\n" * full)
    made = journal.Journal(tmp_path, {})
    for told in ({"n": 1}, fills, {"n": 2}, fills):
        made.put(told)
    made.end("closed")
    assert [each.closed for each in files] == [True] * 4
    assert [len(copy) for copy in (*copies, aside.read_bytes())] == [full] * 3
    start, end = lines(file)
    assert (start["kind"], end["kind"], end["lost"]) == ("start", "end", 0)
    assert lines(aside)[:2] == [start, {"n": 2}]
    assert sorted(tmp_path.iterdir()) == [file, aside]


def test_a_record_that_cannot_be_written_is_counted_and_the_next_ones_come_out(
    tmp_path: Path,
) -> None:
    def breaks() -> Record:
        raise OSError("Nome Secreto")

    logs = tmp_path / "data" / "logs"
    made = journal.Journal(logs, {})
    for told in (breaks, {"n": object()}, {"n": np.bool_(True)}, {"n": 2}):
        made.put(told)
    made.end("fault")
    [_, *told, end] = lines(logs / journal.FILE)
    del end["at"], end["up"]
    assert told == [{"n": 1.0}, {"n": 2}]
    assert end == {"kind": "end", "opens": False, "cause": "fault", "lost": 2}


def test_an_error_that_ends_the_app_is_told_before_the_end_and_goes_on(
    tmp_path: Path,
) -> None:
    with pytest.raises(KeyError), journal.journal(tmp_path, {}):
        raise KeyError("Nome Secreto")
    [_, fault, end] = lines(tmp_path / journal.FILE)
    assert (fault["where"], fault["fault"]["type"]) == ("main", "KeyError")
    assert (end["cause"], end["lost"]) == ("fault", 0)
    with journal.journal(tmp_path, {}):
        diagnostics.reason("deck.late", seconds=1.5)
    again = diagnostics.described(KeyError(), "main")
    assert [diagnostics.kept(again), diagnostics.kept(again)] == [True, True]
    [start, late, end] = lines(tmp_path / journal.FILE)[3:]
    assert (start["previous"], late["numbers"]) == ("fault", {"seconds": 1.5})
    assert (end["kind"], end["cause"]) == ("end", "closed")
