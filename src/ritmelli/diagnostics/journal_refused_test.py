import errno
import io
import sys
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from io import FileIO
from pathlib import Path
from typing import Any, override
from unittest.mock import Mock

import pytest

from ritmelli import diagnostics
from ritmelli.diagnostics import journal
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.journal_test import lines, sized


@contextmanager
def held(file: Path, aside: Path, /) -> Generator[None]:
    """Only Windows refuses to move a file that something else has open. Elsewhere a
    folder in the place of the copy refuses it."""
    if sys.platform == "win32":
        with file.open("rb"):
            yield
    else:
        aside.mkdir()
        yield
        aside.rmdir()


def test_a_full_file_that_is_held_stops_at_its_ceiling_and_goes_aside_once_let_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ceiling, clock, sizes = (2 << 20) + (256 << 10), [0.0], list[int]()
    monkeypatch.setattr(journal.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(sys, "stderr", closed := io.StringIO())
    closed.close()
    file = tmp_path / journal.FILE
    aside = tmp_path / f"{journal.FILE}.previous"

    def fills() -> Record:
        return sized(ceiling - file.stat().st_size)

    def pulse() -> Record:
        sizes.append(file.stat().st_size)
        clock[0] += journal.PULSE_S
        return {}

    def settled(*given: journal.Told) -> None:
        done = threading.Event()

        def over() -> Record:
            done.set()
            raise ValueError

        for told in (*given, over):
            made.put(told)
        done.wait()

    made = journal.Journal(tmp_path, {})
    settled()
    with held(file, aside):
        settled(fills, {}, *[pulse] * 5)
        assert [*sizes, file.stat().st_size] == [ceiling] * 6
        with pytest.raises((IsADirectoryError, PermissionError)) as kept:
            file.replace(aside)
        monkeypatch.setattr(sys, "stderr", said := io.StringIO())
        journal.Journal(tmp_path, {}).end("closed")
    made.put({"n": 1})
    made.end("closed")
    assert aside.stat().st_size == ceiling - 1
    [start, back, end] = lines(file)
    before = journal.previous_of(file)
    assert before and before.last == (back, end)
    assert (start, back, end["lost"]) == (lines(aside)[0], {"n": 1}, 8)
    text = f"the journal leaves lines out: {kept.value.strerror}\n"
    assert said.getvalue() == text


def test_a_run_that_left_no_line_is_not_told_as_the_one_before_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = type("Full", (FileIO,), {"write": Mock(return_value=0)})
    for disk in (FileIO, full, FileIO):
        monkeypatch.setattr(journal, "FileIO", disk)
        journal.Journal(tmp_path, {}).end("closed")
    [_, end, start, _] = lines(tmp_path / journal.FILE)
    assert (end["cause"], start["previous"]) == ("closed", None)


def test_a_disk_that_refuses_is_told_once_and_gets_another_try_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clock, room, files = [0.0], [0], list[FileIO]()
    pulse = journal.PULSE_S
    logs = tmp_path / "logs"
    logs.touch()

    class Filling(FileIO):
        @override
        def write(self, line: Any, /) -> int:
            if line and not room[0]:
                raise OSError(errno.ENOSPC, "No space left on device")
            written = super().write(line[: room[0]])
            room[0] -= written
            return written

        @override
        def close(self) -> None:
            super().close()
            raise OSError(errno.EIO, "Input/output error")

    def opened(path: Path, mode: str) -> FileIO:
        files.append(Filling(path, mode))
        return files[-1]

    def at(now: float, left: int, /) -> Callable[[], Record]:
        def told() -> Record:
            clock[0], room[0] = now, left
            return {"at": now}

        return told

    def a_folder_again() -> Record:
        logs.unlink()
        return at(2 * pulse - 0.1, 9000)()

    monkeypatch.setattr(journal.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(journal, "FileIO", opened)
    made = journal.Journal(logs, {})
    never_begun = (at(pulse, 9000), a_folder_again, at(2 * pulse, 9000))
    full_again = (at(4 * pulse, 0), {"n": 3}, at(5 * pulse, 9000))
    begun = ({"n": 1}, sized(9000), {"n": 2}, *full_again, {"n": 4})
    for told in (*never_begun, *begun, at(5 * pulse, 0), at(5 * pulse, 9000)):
        made.put(told)
    made.end("closed")
    [start, *told, end] = lines(logs / journal.FILE)
    assert (start["kind"], told, end["kind"]) == ("start", [{"n": 1}, {"n": 4}], "end")
    assert end["lost"] == 10
    assert [each.closed for each in files] == [True] * 4
    [_, *said] = capsys.readouterr().err.splitlines()
    assert said == [
        "the journal leaves lines out: no room for a whole line",
        "the journal leaves lines out: No space left on device",
    ]


def test_an_error_that_ends_the_app_is_told_before_the_end_and_goes_on(
    tmp_path: Path,
) -> None:
    with pytest.raises(KeyError), journal.journal(tmp_path, {}):
        raise KeyError
    [_, fault, end] = lines(tmp_path / journal.FILE)
    assert (fault["where"], fault["fault"]["type"]) == ("main", "KeyError")
    assert (end["cause"], end["lost"]) == ("fault", 0)
    with pytest.raises(KeyboardInterrupt), journal.journal(tmp_path, {}):
        raise KeyboardInterrupt
    again = diagnostics.described(KeyError(), "main")
    assert [diagnostics.kept(again), diagnostics.kept(again)] == [True, True]
    [_, end] = lines(tmp_path / journal.FILE)[3:]
    assert (end["kind"], end["cause"]) == ("end", "closed")


def test_the_journal_pauses_once_in_each_slice_of_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paused = list[tuple[int, float]]()

    def fills() -> Record:
        for _ in range(journal.MOST_WAITING - 1):
            made.put({})
        made.put(lambda: made.ended("closed"))
        return {}

    def pause(seconds: float) -> None:
        written = (tmp_path / journal.FILE).read_bytes().count(b"\n") - 1
        paused.append((written, seconds))

    monkeypatch.setattr(journal.time, "sleep", pause)
    made = journal.Journal(tmp_path, {})
    [writer] = [each for each in threading.enumerate() if each.name == "journal"]
    made.put(fills)
    writer.join()
    slices = range(0, journal.MOST_WAITING, journal.SLICE)
    assert paused == [(1 + before, journal.PAUSE_S) for before in slices]
