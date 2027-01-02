import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Effect, Emit
from ritmelli.kernel.codec import Json
from ritmelli.kernel.effect import Executor
from ritmelli.kernel.keeper import Keeper, Snapshot
from ritmelli.ports.analysis import run as analysis
from ritmelli.reports import consent
from ritmelli.reports import start as reports
from ritmelli.reports.installation import Installation
from ritmelli.sources import children
from ritmelli.sources.effects import SearchTracks
from ritmelli.storage import disk
from ritmelli.storage.legacy import folder
from ritmelli.storage.shelf.deletions_test import NAME
from ritmelli.storage.shelf.downloaded_again_test import ROW, SONG, files, refuse
from ritmelli.transports import run
from ritmelli.transports.run_data_test import posted, sent
from ritmelli.transports.run_test import asked, cold, heard, quiet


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


def test_the_reports_are_ready_before_the_sound_start_before_the_page_and_stop_in_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    happened, real_stop = list[object](), Keeper.stop
    before = set(threading.enumerate())
    reports_folder = tmp_path / "Ritmelli" / "reports"
    (kept := Installation(reports_folder)).draw(lambda: True)

    def ready(_keeper: Keeper, code: Installation, *given: object) -> str:
        happened.append((code.id, *given))
        return "the sender"

    def start(_keeper: Keeper, sender: object) -> Callable[[], None]:
        opened = set(threading.enumerate()) - before
        served = any("run_until_complete" in each.name for each in opened)
        happened.append(f"{sender} started, page served: {served}")
        return lambda: happened.append("reports stopped")

    def stop(keeper: Keeper) -> None:
        real_stop(keeper)
        happened.append("keeper stopped")

    monkeypatch.setattr(reports, "ready", ready)
    monkeypatch.setattr(reports, "start", start)
    monkeypatch.setattr(Keeper, "stop", stop)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, happened)
    run.served(0).close()
    given = (kept.id, consent.text(run.ui_folder()), reports_folder)
    opened = [given, "sound started", "the sender started, page served: False"]
    stopped = ["keeper stopped", "reports stopped", "sound stopped"]
    assert happened == [*opened, *stopped]


def test_a_page_still_told_of_a_change_as_the_app_closes_leaves_no_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    telling, release, real_stop = threading.Event(), threading.Event(), Keeper.stop

    def held(now: Snapshot, /) -> None:
        if now.state[WindowState].closing:
            telling.set()
            release.wait(5)

    def start(keeper: Keeper, _sender: object) -> Callable[[], None]:
        keeper.subscribe(held)
        return lambda: None

    def stop(keeper: Keeper) -> None:
        release.set()
        real_stop(keeper)

    monkeypatch.setattr(reports, "start", start)
    monkeypatch.setattr(Keeper, "stop", stop)
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    running = run.served(0)
    address = f"127.0.0.1:{running.port}"
    events = asked(address, "GET", "/api/events")
    heard(events)
    waiting = sent(address, "shutdown", {})
    assert telling.wait(1)
    running.close()
    waiting.close()
    assert capsys.readouterr().err == ""


def test_the_app_opens_with_no_youtube_process_only_when_the_system_refuses_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    errors = [RuntimeError, OSError(12, "Not enough memory")]
    monkeypatch.setattr(children, "open_child", Mock(side_effect=errors))
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    quiet(monkeypatch, [])
    with pytest.raises(RuntimeError):
        run.served(0)
    running = run.served(0)
    contract = asked(f"127.0.0.1:{running.port}", "GET", "/api/contract")
    running.close()
    assert contract.status == 200
    assert capsys.readouterr().err == (
        "YouTube not warmed up, the first search or song opens its process:"
        " [Errno 12] Not enough memory\n"
    )


def test_a_song_deleted_as_it_plays_leaves_no_file_once_the_app_closed_its_readers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    happened, unlink = list[object](), Path.unlink
    readers = ["sound started", "analysis ended"]
    audio = tmp_path / "Ritmelli" / "library" / NAME
    records: list[Json] = [ROW | {"file": NAME}]
    shelf: Json = {"version": 1, "records": records, "imported": []}
    disk.write(audio.with_name("shelf.json"), shelf)
    audio.touch()

    def held(path: Path, missing_ok: bool = False) -> None:
        if path == audio and happened != [*readers, "sound stopped", "children closed"]:
            refuse()
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", held)
    monkeypatch.setattr(analysis, "close", partial(happened.append, "analysis ended"))
    monkeypatch.setattr(children, "close", partial(happened.append, "children closed"))
    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    sound = quiet(monkeypatch, happened)
    running = run.served(0)
    address = f"127.0.0.1:{running.port}"
    posted(address, "play", {"id": SONG.id})
    assert sound.loaded.wait(1)
    posted(address, "delete", {"id": SONG.id})
    running.close()
    assert files(tmp_path / "Ritmelli") == set()
