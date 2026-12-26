from io import FileIO
from pathlib import Path
from threading import Event, Thread, current_thread, main_thread
from typing import Any, Self, override
from unittest.mock import Mock

import pytest

from ritmelli.diagnostics import journal
from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.journal_test import lines
from ritmelli.machine import error_dialog, single_instance
from ritmelli.storage.legacy import folder
from ritmelli.transports.unopened import recorded


class Lock:
    """The lock of the app, free at first. As it goes it keeps what the journal has."""

    def __init__(self, data: Path, /) -> None:
        self.kept = list[Record]()
        self.free = Event()
        self.free.set()
        self._data = data

    def claim(self, name: str, /) -> Self:
        assert name == single_instance.INSTANCE
        self.free.clear()
        return self

    def release(self) -> None:
        for file in self._data.glob(f"*/logs/{journal.FILE}"):
            self.kept += lines(file)
        self.free.set()


@pytest.fixture
def lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Lock:
    made = Lock(tmp_path)
    monkeypatch.setattr(single_instance, "claim", made.claim)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(error_dialog, "let_threads_run", Mock())
    return made


@pytest.mark.parametrize(
    ("asked", "answer"),
    [
        ("machine.single_instance.claim", Mock(return_value=None)),
        ("machine.single_instance.claim", Mock(side_effect=AttributeError)),
        ("machine.single_instance.claim", Mock(side_effect=OSError)),
        ("storage.legacy.folder.base", Mock(side_effect=RuntimeError)),
    ],
)
def test_an_app_that_cannot_record_breaks_the_same_and_keeps_no_lock(
    asked: str,
    answer: Mock,
    lock: Lock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error = ImportError("the library does not load")
    monkeypatch.setattr(f"ritmelli.{asked}", answer)
    with pytest.raises(ImportError) as raised, recorded():
        raise error
    assert (raised.value, lock.free.wait(1), answer.call_count) == (error, True, 1)
    assert [*tmp_path.iterdir()] == []


def test_a_slow_disk_keeps_the_lock_until_it_is_done_and_does_not_hold_the_error(
    lock: Lock, monkeypatch: pytest.MonkeyPatch
) -> None:
    done, join = Event(), Thread.join
    waits, given = list[tuple[float | None, Thread]](), list[tuple[Thread, Thread]]()

    class Slow(FileIO):
        @override
        def write(self, line: Any, /) -> int:
            done.wait()
            return super().write(line)

    def joined(thread: Thread, timeout: float | None = None) -> None:
        waits.append((timeout, current_thread()))
        if timeout is None:
            done.set()
        join(thread, timeout)

    def let_threads_run(until: Thread, /) -> None:
        given.extend([(current_thread(), until)] if until.ident else [])

    monkeypatch.setattr(journal, "FileIO", Slow)
    monkeypatch.setattr(journal, "LAST_WORDS_S", 0)
    monkeypatch.setattr(Thread, "join", joined)
    monkeypatch.setattr(error_dialog, "let_threads_run", let_threads_run)
    with pytest.raises(AttributeError), recorded():
        raise AttributeError
    [(shows, last)] = given
    assert (lock.free.wait(1), waits) == (True, [(0, shows), (None, last)])
    assert [each["kind"] for each in lock.kept] == ["start", "fault", "end"]
    assert (shows, last.daemon) == (main_thread(), True)
