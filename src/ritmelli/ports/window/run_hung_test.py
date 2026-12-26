import ctypes
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import override

import pytest

from ritmelli.ports.window import run
from ritmelli.ports.window.run_test import HWND, Window, lived


def test_a_window_that_hangs_gives_its_own_thread_from_when_it_shows_until_it_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hung: list[int | None] = []

    def is_hung(handle: ctypes.c_void_p) -> int:
        return int(handle.value in hung)

    def life(window: Window) -> None:
        opening = threading.Thread(target=window.events.before_show.set)
        opening.start()
        opening.join(1)
        hung.append(HWND)
        assert run.hung() is None
        window.events.shown.set()
        assert run.hung() == opening.ident
        hung.clear()
        assert run.hung() is None
        hung.append(HWND)
        window.events.closed.set()
        assert run.hung() is None

    windll = SimpleNamespace(user32=SimpleNamespace(IsHungAppWindow=is_hung))
    monkeypatch.setattr(ctypes, "windll", windll, raising=False)
    lived(monkeypatch, tmp_path, life)


def test_a_window_that_closed_is_not_asked_about_when_its_shown_comes_late(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def life(window: Window) -> None:
        class ShownMeanwhile(list[tuple[int, int]]):
            @override
            def clear(self) -> None:
                super().clear()
                window.events.shown.set()

        monkeypatch.setattr(run, "handle_threads", ShownMeanwhile())
        window.events.before_show.set()
        window.events.closed.set()
        assert run.hung() is None
        window.events.shown.set()
        assert run.hung() is None

    def is_hung(_handle: ctypes.c_void_p) -> int:
        return 1

    windll = SimpleNamespace(user32=SimpleNamespace(IsHungAppWindow=is_hung))
    monkeypatch.setattr(ctypes, "windll", windll, raising=False)
    lived(monkeypatch, tmp_path, life)
