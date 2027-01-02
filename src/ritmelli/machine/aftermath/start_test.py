import io
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

import pytest

from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls_test import Told
from ritmelli.kernel.codec import Json
from ritmelli.machine import aftermath, windows_log
from ritmelli.machine.aftermath import filter_state, readers, start
from ritmelli.machine.aftermath.readers import Opening, Reader, lines
from ritmelli.storage import disk
from ritmelli.update import client, run_state


def state(folder: Path, error: Exception, /, **others: object) -> bytes:
    """What the update task leaves after a round that the error stopped."""
    run_state.write(folder, {"estado": "parado", **others, **client.failure(error)})
    return (folder / run_state.NAME).read_bytes()


def opened(app: Path, *states: bytes | None) -> list[float | None]:
    """The app opens, reads each state in a turn of its own, None for no file, and
    closes. No wait is real. Gives how long each one is."""
    file, waits = app / "atualizacao" / run_state.NAME, list[float | None]()
    file.parent.mkdir(exist_ok=True)

    def wait(_event: threading.Event, seconds: float | None = None) -> bool:
        waits.append(seconds)
        if len(waits) > len(states):
            return True
        file.unlink(missing_ok=True)
        if (left := states[len(waits) - 1]) is not None:
            file.write_bytes(left)
        return False

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(calls, "AGAIN_S", 0.0)
        patch.setattr(start, "STOP_S", 9.0)
        patch.setattr(windows_log, "events", mock.Mock(return_value=iter(())))
        patch.setattr(filter_state, "FILTER_DLL", "no filter/micfx.dll")
        patch.setattr(sys, "executable", str(app / "ritmelli.exe"))
        patch.setattr(start, "Event", type("Paced", (threading.Event,), {"wait": wait}))
        patch.setattr(start.Event, "is_set", bool)
        start.start(app / "data")()
    return waits


def reading() -> threading.Thread:
    [thread] = [each for each in threading.enumerate() if each.name == "aftermath"]
    return thread


def test_what_breaks_leaves_one_fault_until_it_goes_well_and_stops_no_other_reader(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("broken", "broken_test", "broken_measure"):
        (tmp_path / f"{name}.py").write_text("1 / 0", "utf-8")
    monkeypatch.setattr(aftermath, "__path__", [*aftermath.__path__, str(tmp_path)])
    turns = list[Json]()

    def odd(_opening: Opening, bookmark: Json, /) -> Json:
        turns.append(bookmark)
        raise TypeError("Nome Secreto")

    monkeypatch.setitem(readers.readers, "odd", odd)
    wrong = state(tmp_path, LookupError())
    refused = wrong.replace(b"LookupError", b"Nome Secreto")
    torn = [b"[]", b'{"fault": {}}', b'{"fault": 5}']
    waits = opened(tmp_path, refused, refused, *torn, wrong, b"", wrong)
    assert (waits, turns) == ([20, *[600] * 8], [None] * 8)
    only = {"updater": readers.readers["updater"]}
    monkeypatch.setattr(start, "readers", only)
    file = tmp_path / "atualizacao" / run_state.NAME
    refusals = [PermissionError(13, "x")]

    def refuses(*given: object, **_: object) -> object:
        if refusals and given[:2] == (file, "rb"):
            raise refusals.pop()
        return mock.DEFAULT

    monkeypatch.setattr(io, "open", mock.Mock(wraps=io.open, side_effect=refuses))
    assert opened(tmp_path, wrong, wrong + b" ") == [20, 600, 600]
    told = [(each["process"], each["where"], each["opens"]) for each in recorded]
    broken, well = ("app", "aftermath.updater", True), ("updater", "round", True)
    others = [("app", f"aftermath.{name}", True) for name in ("broken", "odd")]
    assert {*told[:3]} == {broken, *others}
    assert told[3:] == [well, broken, others[0], broken, well]
    assert "Secreto" not in str(recorded)


def test_a_reader_goes_on_from_its_bookmark_when_the_disk_refuses_it_or_the_app_reopens(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The installed app carries no test, and no pytest.ini."""
    monkeypatch.setattr(start, "PYTEST_INI", tmp_path / "pytest.ini")
    monkeypatch.setattr(aftermath, "__path__", [])
    given, write, written = list[tuple[object, ...]](), disk.write_bytes, list[bytes]()

    def refuses(path: Path, data: bytes, /) -> None:
        if len(given) in (3, 4):
            raise OSError
        write(path, data)
        written.append(data)

    def odd(opening: Opening, bookmark: Json, /) -> Json:
        given.append((opening.app, opening.logs, bookmark))
        return min(len(given), 3)

    monkeypatch.setattr(start, "readers", {"odd": odd})
    monkeypatch.setattr(disk, "write_bytes", refuses)
    opened(tmp_path, *[None] * 6)
    assert written == [b'{"odd": %d}\n' % each for each in (1, 2, 3)]
    opened(tmp_path, None)
    folders, bookmarks = (tmp_path, tmp_path / "data/logs"), (None, 1, 2, 3, 3, 3, 3)
    assert given == [(*folders, each) for each in bookmarks]
    assert [each["where"] for each in recorded] == ["aftermath.bookmarks"]


def test_a_damaged_line_loses_one_bookmark_and_a_file_that_cannot_be_read_loses_none(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, given = tmp_path / "data/logs/aftermath.json", list[Json]()
    attempts = iter([tmp_path, tmp_path, file])

    def odd(_opening: Opening, bookmark: Json, /) -> Json:
        given.append(bookmark)
        return bookmark

    def refused_twice(_file: Path, stopped: threading.Event, /) -> Iterator[bytes]:
        return lines(next(attempts), stopped)

    monkeypatch.setattr(start, "readers", {"odd": odd})
    monkeypatch.setattr(start, "lines", refused_twice)
    disk.write_bytes(file, b'{"a": \xff}\n5\n{"odd": 7}\n{"b": 8}\n{"o')
    opened(tmp_path, None, None, None)
    assert [each["where"] for each in recorded] == ["aftermath.bookmarks"]
    assert (given, file.read_bytes()) == ([7], b'{"odd": 7}\n{"b": 8}\n')


def test_the_app_that_closes_before_the_first_read_does_not_wait_for_it() -> None:
    stop = start.start(Path())
    thread, asked = reading(), time.monotonic()
    stop()
    assert (time.monotonic() - asked < 0.5, thread.is_alive()) == (True, False)


def test_the_app_that_closes_leaves_a_long_file_in_the_middle(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    file, begun, ran = tmp_path / "logs/aftermath.json", threading.Event(), list[Json]()
    file.parent.mkdir()
    file.write_bytes(b"{}\n" * 1_000_000)

    def noted(file: Path, stopped: threading.Event, /) -> Iterator[bytes]:
        begun.set()
        return lines(file, stopped)

    monkeypatch.setattr(start, "lines", noted)
    odd = dict[str, Reader](odd=lambda _, bookmark: ran.append(bookmark))
    monkeypatch.setattr(start, "readers", odd)
    monkeypatch.setattr(start, "FIRST_S", 0.0)
    stop = start.start(tmp_path)
    thread = reading()
    assert begun.wait(5)
    asked = time.monotonic()
    stop()
    took = time.monotonic() - asked
    assert (took < 0.9, thread.is_alive(), ran, recorded) == (True, False, [], [])


def test_the_app_that_closes_gives_up_on_a_read_that_hangs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hung, freed, after = threading.Event(), threading.Event(), list[Json]()

    def hangs(_opening: Opening, _bookmark: Json, /) -> Json:
        hung.set()
        freed.wait(8)
        return "read"

    each = dict[str, Reader](first=lambda _, _none: 1, hangs=hangs)
    each["late"] = lambda _, bookmark: after.append(bookmark)
    monkeypatch.setattr(start, "readers", each)
    monkeypatch.setattr(start, "FIRST_S", 0.0)
    stop = start.start(tmp_path)
    thread = reading()
    assert hung.wait(5)
    with mock.patch.object(thread, "join", wraps=thread.join) as join:
        asked = time.monotonic()
        stop()
        took = time.monotonic() - asked
    join.assert_called_once_with(1)
    assert (0.9 < took < 2, thread.is_alive(), thread.daemon) == (True, True, True)
    freed.set()
    thread.join()
    kept = (tmp_path / "logs/aftermath.json").read_text("utf-8")
    assert (after, kept) == ([], '{"first": 1}\n')
