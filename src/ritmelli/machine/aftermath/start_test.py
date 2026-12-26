import io
import sys
import threading
import time
from pathlib import Path
from typing import NoReturn
from unittest import mock

import pytest

from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.aftermath import start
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
        patch.setattr(sys, "executable", str(app / "ritmelli.exe"))
        patch.setattr(start, "Event", type("Paced", (threading.Event,), {"wait": wait}))
        start.start()()
    return waits


def reading() -> threading.Thread:
    [thread] = [each for each in threading.enumerate() if each.name == "aftermath"]
    return thread


def test_a_read_that_breaks_leaves_one_fault_until_one_goes_well(
    tmp_path: Path, recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrong = state(tmp_path, LookupError())
    refused = wrong.replace(b"LookupError", b"Nome Secreto")
    torn = [b"[]", b'{"fault": {}}', b'{"fault": 5}']
    waits = opened(tmp_path, refused, refused, *torn, wrong, b"", wrong)
    assert waits == [20, *[600] * 8]
    opens = [mock.DEFAULT, PermissionError(13, "x"), mock.DEFAULT, mock.DEFAULT]
    monkeypatch.setattr(io, "open", mock.Mock(wraps=io.open, side_effect=opens))
    assert opened(tmp_path, wrong, wrong) == [20, 600, 600]
    told = [(each["process"], each["where"], each["opens"]) for each in recorded]
    broken, well = ("app", "aftermath.updater", True), ("updater", "round", True)
    assert told == [broken, well, broken, broken, well]


def test_the_app_that_closes_before_the_first_read_does_not_wait_for_it() -> None:
    stop = start.start()
    thread, asked = reading(), time.monotonic()
    stop()
    assert (time.monotonic() - asked < 0.5, thread.is_alive()) == (True, False)


def test_the_app_that_closes_gives_up_on_a_read_that_hangs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hung, freed = threading.Event(), threading.Event()

    def hangs(*_: object, **__: object) -> NoReturn:
        hung.set()
        freed.wait(8)
        raise FileNotFoundError

    monkeypatch.setattr(Path, "open", hangs)
    monkeypatch.setattr(start, "FIRST_S", 0.0)
    stop = start.start()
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
