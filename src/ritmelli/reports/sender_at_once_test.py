import os
import shutil
import threading
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from queue import SimpleQueue
from time import sleep
from timeit import timeit
from unittest.mock import Mock

import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel import Emit, Role, State
from ritmelli.kernel.codec import Json
from ritmelli.kernel.effect import Executor
from ritmelli.kernel.keeper import Keeper
from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports import sender, start
from ritmelli.reports.installation import Installation
from ritmelli.reports.installation_test import YES
from ritmelli.reports.outline import registry_with_contract
from ritmelli.reports.post import Answer, Server
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender import Sender
from ritmelli.reports.sender_test import NO, TAKEN, Run
from ritmelli.reports.spool import Spool
from ritmelli.reports.spool_test import names, refuse
from ritmelli.reports.start_test import REAL
from ritmelli.storage.effects import SaveSettings

ANOTHER_NO = TelemetryState("off", "3")
WAITING = ["first", "second"]


@contextmanager
def held(
    folder: Path, opening: Callable[[Sender], object] = lambda app: app.start(YES)
) -> Generator[tuple[Sender, Installation, threading.Event]]:
    """A sender whose first post waits for the event, with another report behind it."""
    asked, let_go = threading.Event(), threading.Event()

    def post(*_: object) -> Answer:
        asked.set()
        let_go.wait()
        return TAKEN

    (saved := Installation(folder)).draw(lambda: True)
    spool, before = Spool(folder), set(threading.enumerate())
    for name in WAITING:
        assert spool.put(REPORT | {"id": name, "installation": saved.id})
    app = Sender(spool, Mock(Server, post=post), saved, "3", lambda _: True)
    opening(app)
    [sending] = set(threading.enumerate()) - before
    try:
        assert asked.wait(5)
        yield app, saved, let_go
    finally:
        app.stop()
        let_go.set()
        sending.join()


def left(folder: Path) -> tuple[str | None, list[str]]:
    """What the next opening finds when the app ends now."""
    waiting = sorted(each.stem for each in (folder / "waiting").iterdir())
    return Installation(folder).id, waiting


def occupied(patch: pytest.MonkeyPatch, file: Path, seconds: float) -> None:
    """Another program has the file for so long. It can be emptied after that, and never
    deleted. A try takes as long as 4 rests, and only tries and rests move the clock."""
    truncate, passed = os.truncate, list[float]()

    def clock() -> float:
        return round(sum(passed), 3)

    def truncated(path: Path, size: int) -> None:
        began = clock()
        passed.append(4 * sender.disk.STEP)
        if began < seconds:
            raise PermissionError
        truncate(path, size)

    patch.setattr(sender, "sleep", passed.append)
    patch.setattr(sender, "monotonic", clock)
    patch.setattr(os, "truncate", truncated)
    refuse(patch, "unlink", file)


def test_no_choice_is_saved_with_the_code_of_before_a_no_and_a_close_takes_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saves, all_saved = list[tuple[Json, str | None]](), threading.Event()
    truncate = os.truncate

    def save(effect: SaveSettings, _emit: Emit, /) -> None:
        saves.append((effect.value, Installation(tmp_path).id))
        if len(saves) == 4:
            all_saved.set()

    def truncated(path: Path, size: int) -> None:
        all_saved.wait(0.3)
        truncate(path, size)

    found = {**REAL, SaveSettings: Executor(SaveSettings, "storage", save)}
    keeper = Keeper(registry_with_contract()[0], found, State().put(YES))
    keeper.subscribe(lambda _: sleep(0.05))
    keeper.start()
    begin = partial(start.start, keeper)
    with held(tmp_path, lambda app: begin(start.Beside(app, None))) as (app, *_):
        monkeypatch.setattr(os, "truncate", truncated)
        for on in (False, True):
            keeper.submit("telemetry", {"on": on, "text": "3"}, Role.PC, "")
        keeper.stop()
        assert left(tmp_path) == (None, WAITING)
        app.stop()
        assert left(tmp_path) == (None, [])
    assert saves == [(each, None) for each in ("off", "3", "on", "3")]


def test_a_no_tries_again_to_erase_the_code_and_then_takes_what_carries_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rest = sender.disk.STEP
    limit = sender.disk.TRIES * rest
    for seconds in (limit - 5 * rest, limit):
        folder = tmp_path / str(seconds)
        with held(folder) as (app, saved, _), monkeypatch.context() as taken:
            code = saved.id
            occupied(taken, folder / "installation.json", seconds)
            for each in (NO, YES):
                app.follow(each)
            app.take_back_code()
            assert sender.monotonic() == round(limit - rest, 3)
            assert left(folder) == ((None, WAITING) if seconds < limit else (code, []))


def test_what_left_keeps_its_copy_on_a_full_disk_and_what_a_no_ends_never_leaves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, died = tmp_path / "reports", tmp_path / "died"
    full_disk = Mock(side_effect=OSError(28, "No space left on device"))
    with held(folder) as (app, _, let_go):
        waited = (folder / "waiting" / "first.json").read_bytes()
        for each in (NO, YES):
            app.follow(each)
        app.take_back_code()
        assert left(folder) == (None, WAITING)
        shutil.copytree(folder, died)
        monkeypatch.setattr(os, "fsync", full_disk)
        let_go.set()
        assert until(lambda: left(folder) == (None, []))
        copies = {each.name: each.read_bytes() for each in (folder / "sent").iterdir()}
        assert copies == {"1-first.json": waited}
    monkeypatch.undo()
    run = Run(monkeypatch, died)
    run.may = lambda report: run.code.may_leave(report, run.choice, "3")
    run.sender.start()
    assert (run.posted, names(run.spool)) == ([], [])


def test_the_close_waits_for_no_copy_of_what_left_after_a_no(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flushing, closed = threading.Event(), threading.Event()
    copy = tmp_path / "sent" / "1-first.json"

    def late(_: int) -> None:
        flushing.set()
        closed.wait(2)

    with held(tmp_path) as (app, _, let_go):
        app.follow(NO)
        app.take_back_code()
        monkeypatch.setattr(os, "fsync", late)
        let_go.set()
        assert until(lambda: flushing.is_set() or copy.exists())
        took = timeit(app.stop, number=1)
        closed.set()
        assert took < 0.5 and left(tmp_path) == (None, [])


def test_the_code_of_the_next_yes_comes_after_what_a_late_no_takes_back_and_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    behind, waits = list[threading.Thread](), SimpleQueue[threading.Thread]()
    drawing = threading.Lock()
    truncate, uuid4, here = os.truncate, uuid.uuid4, threading.get_ident()

    class Turn:
        def __enter__(self) -> None:
            if not drawing.acquire(blocking=False):
                waits.put(threading.current_thread())
                drawing.acquire()

        def __exit__(self, *_: object) -> None:
            after = [*behind]
            behind.clear()
            drawing.release()
            for each in after:
                each.join()

    def truncated(path: Path, size: int) -> None:
        if threading.get_ident() == here:
            let_go.set()
            assert waits.get(timeout=1).name == sender.NAME
        truncate(path, size)

    def drawn() -> uuid.UUID:
        behind.append(threading.Thread(target=app.take_back_code))
        behind[0].start()
        assert waits.get(timeout=1) is behind[0]
        return uuid4()

    monkeypatch.setattr(sender, "Lock", Turn)
    with held(tmp_path) as (app, saved, let_go):
        old = saved.id
        monkeypatch.setattr(os, "truncate", truncated)
        monkeypatch.setattr(uuid, "uuid4", drawn)
        for each in (NO, ANOTHER_NO, YES):
            app.follow(each)
        app.take_back_code()
        assert until(lambda: saved.id not in (None, old))
        monkeypatch.undo()
    assert saved.id is not None and left(tmp_path) == (saved.id, [])


def test_following_a_no_waits_for_no_disk_and_opens_no_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawing = threading.Lock()
    monkeypatch.setattr(sender, "Lock", lambda: drawing)
    with held(tmp_path) as (app, saved, _), drawing:
        before = set(threading.enumerate())
        for each in (NO, ANOTHER_NO, ANOTHER_NO, YES):
            app.follow(each)
        assert set(threading.enumerate()) == before
        assert left(tmp_path) == (saved.id, WAITING) and saved.id is not None
