import threading
import time
from pathlib import Path

import pytest

from ritmelli.kernel import Effect, Emit
from ritmelli.kernel.effect import Executor
from ritmelli.sources import children
from ritmelli.sources.effects import SearchTracks
from ritmelli.storage.legacy import folder
from ritmelli.storage.shelf import run as shelf
from ritmelli.transports import run
from ritmelli.transports.run_data_test import sent
from ritmelli.transports.run_test import cold, quiet


def test_closing_cuts_a_search_that_still_waits(
    tmp_path: Path, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    asking, released = threading.Event(), threading.Event()
    request.addfinalizer(released.set)
    real_mixed = run.mixed_executors

    def search(_effect: SearchTracks, _emit: Emit, /) -> None:
        asking.set()
        released.wait(5)

    def mixed() -> dict[type[Effect], Executor]:
        made = real_mixed()
        return {**made, SearchTracks: made[SearchTracks]._replace(run=search)}

    monkeypatch.setattr(run, "mixed_executors", mixed)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0)
    waiting = sent(f"127.0.0.1:{running.port}", "search", {"text": "vela"})
    assert asking.wait(1)
    began = time.monotonic()
    running.close()
    assert time.monotonic() - began < 1
    with pytest.raises(ConnectionError):
        waiting.getresponse()


def test_closing_deletes_the_files_that_wait_once_the_sound_let_go_of_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    happened: list[object] = []

    def delete_waiting() -> tuple[str, ...]:
        happened.append("deleted")
        return ("one waits",)

    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, happened)
    running = run.served(0)
    monkeypatch.setattr(shelf, "delete_waiting", delete_waiting)
    running.close()
    assert happened == ["sound started", "sound stopped", "deleted"]
    assert capsys.readouterr().err == "one waits\n"
