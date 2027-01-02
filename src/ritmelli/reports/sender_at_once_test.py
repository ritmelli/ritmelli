import os
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest

from ritmelli.ports.sound_device.start_test import until
from ritmelli.reports import sender
from ritmelli.reports.installation import Installation
from ritmelli.reports.installation_test import YES
from ritmelli.reports.post import Answer, Server
from ritmelli.reports.report_test import REPORT
from ritmelli.reports.sender import Sender
from ritmelli.reports.sender_test import NO, TAKEN
from ritmelli.reports.spool import Spool


class Inline(threading.Thread):
    start = threading.Thread.run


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


def test_a_no_takes_back_the_code_and_all_that_waits_while_a_post_is_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for kind in (threading.Thread, Inline):
        with held(folder := tmp_path / kind.__name__) as (app, saved, let_go):
            old = saved.id
            monkeypatch.setattr(sender, "Thread", kind)
            app.follow(NO)
            assert until(lambda at=folder: left(at) == (None, []))
            monkeypatch.undo()
            app.follow(YES)
            let_go.set()
            assert until(lambda at=saved: at.id is not None)
        assert left(folder) == (saved.id, []) and saved.id not in (None, old)


def test_the_code_of_the_next_yes_comes_after_what_a_late_thread_takes_back_and_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    late, drawing, waited = list[Callable[[], None]](), threading.Lock(), Mock()
    truncate, here = os.truncate, threading.get_ident()

    class Turn:
        def __enter__(self) -> None:
            if not drawing.acquire(blocking=False):
                waited()
                drawing.acquire()

        def __exit__(self, *_: object) -> None:
            drawing.release()
            while late and Installation(tmp_path).id is not None:
                late.pop()()

    def slow(target: Callable[[], None], **_: object) -> Mock:
        return Mock(start=partial(late.append, target))

    def truncated(path: Path, size: int) -> None:
        if threading.get_ident() == here:
            assert left(tmp_path)[1] == ["first", "second"]
            let_go.set()
            assert until(lambda: waited.called)
        truncate(path, size)

    monkeypatch.setattr(sender, "Lock", Turn)
    with held(tmp_path) as (app, saved, let_go):
        old = saved.id
        monkeypatch.setattr(sender, "Thread", slow)
        monkeypatch.setattr(os, "truncate", truncated)
        for each in (NO, YES):
            app.follow(each)
        late.pop(0)()
        assert until(lambda: saved.id is not None)
        monkeypatch.undo()
    assert not late and left(tmp_path) == (saved.id, [])
    assert saved.id not in (None, old)


def test_following_a_no_waits_for_no_disk_also_when_the_system_refuses_a_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawing = threading.Lock()
    monkeypatch.setattr(sender, "Lock", lambda: drawing)
    with held(tmp_path) as (app, saved, _), drawing:
        before, waiting = set(threading.enumerate()), ["first", "second"]
        with monkeypatch.context() as refused:
            refused.setattr(threading.Thread, "start", Mock(side_effect=RuntimeError))
            app.follow(NO)
        assert left(tmp_path) == (saved.id, waiting) and saved.id is not None
        for each in (YES, YES):
            app.follow(each)
        [opened] = set(threading.enumerate()) - before
        assert (opened.name, opened.daemon) == (sender.NAME, True)
        assert left(tmp_path) == (saved.id, waiting) and saved.id is not None
    assert left(tmp_path) == (None, [])
