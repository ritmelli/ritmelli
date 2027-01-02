import json
import os
import threading
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from queue import SimpleQueue
from unittest.mock import Mock

import pytest

from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports import sender
from ritmelli.reports.installation import Installation
from ritmelli.reports.installation_test import YES
from ritmelli.reports.post import Answer, Server
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender import Sender
from ritmelli.reports.sender_test import NO, TAKEN, followed_with_no_new_thread
from ritmelli.reports.spool import Spool

ANOTHER_NO = TelemetryState("off", "3")


@contextmanager
def held(folder: Path) -> Generator[tuple[Sender, Installation, threading.Event]]:
    """A sender whose first post waits for the event, with another report behind it."""
    asked, let_go = threading.Event(), threading.Event()

    def post(*_: object) -> Answer:
        asked.set()
        let_go.wait()
        return TAKEN

    (saved := Installation(folder)).draw(lambda: True)
    spool, before = Spool(folder), set(threading.enumerate())
    for name in ("first", "second"):
        assert spool.put(REPORT | {"id": name, "installation": saved.id})
    app = Sender(spool, Mock(Server, post=post), saved, "3", lambda _: True)
    app.start(YES)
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


@pytest.mark.parametrize("then", [(), (YES,)])
def test_a_no_takes_back_the_code_and_all_that_waits_while_a_post_is_held(
    tmp_path: Path, then: tuple[TelemetryState, ...]
) -> None:
    with held(tmp_path) as (app, saved, let_go):
        waited = REPORT | {"id": "first", "installation": saved.id}
        app.follow(NO)
        assert until(lambda: left(tmp_path) == (None, []))
        for each in then:
            app.follow(each)
        let_go.set()
        assert until((copy := tmp_path / "sent" / "1-first.json").exists)
        assert json.loads(copy.read_bytes()) == waited


def test_the_code_of_the_next_yes_comes_after_what_a_late_thread_takes_back_and_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    late, behind = list[Callable[[], None]](), list[threading.Thread]()
    drawing, waits = threading.Lock(), SimpleQueue[threading.Thread]()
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

    def slow(target: Callable[[], None], **_: object) -> Mock:
        return Mock(start=partial(late.append, target))

    def truncated(path: Path, size: int) -> None:
        if threading.get_ident() == here:
            let_go.set()
            assert waits.get(timeout=1).name == sender.NAME
        truncate(path, size)

    def drawn() -> uuid.UUID:
        behind.append(threading.Thread(target=late.pop()))
        behind[0].start()
        assert waits.get(timeout=1) is behind[0]
        return uuid4()

    monkeypatch.setattr(sender, "Lock", Turn)
    with held(tmp_path) as (app, saved, let_go):
        old = saved.id
        monkeypatch.setattr(sender, "Thread", slow)
        monkeypatch.setattr(os, "truncate", truncated)
        monkeypatch.setattr(uuid, "uuid4", drawn)
        for each in (NO, ANOTHER_NO, YES):
            app.follow(each)
        late.pop(0)()
        assert until(lambda: saved.id not in (None, old))
        monkeypatch.undo()
    assert saved.id is not None and left(tmp_path) == (saved.id, []) and not late


def test_following_a_no_waits_for_no_disk_also_when_the_system_refuses_a_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawing = threading.Lock()
    monkeypatch.setattr(sender, "Lock", lambda: drawing)
    with held(tmp_path) as (app, saved, _), drawing:
        before, waiting = set(threading.enumerate()), ["first", "second"]
        followed_with_no_new_thread(app, NO)
        assert left(tmp_path) == (saved.id, waiting) and saved.id is not None
        for each in (ANOTHER_NO, ANOTHER_NO, YES):
            app.follow(each)
        [opened] = set(threading.enumerate()) - before
        assert (opened.name, opened.daemon) == (sender.NAME, True)
        assert left(tmp_path) == (saved.id, waiting) and saved.id is not None
