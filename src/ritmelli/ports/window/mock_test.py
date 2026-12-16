import ctypes
import threading
from pathlib import Path

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.window import run, run_test
from ritmelli.ports.window.effects import (
    CloseWindow,
    MaximizeWindow,
    MinimizeWindow,
    RaiseWindow,
    WindowRaised,
    WindowResized,
)
from ritmelli.ports.window.mock import (
    close_window,
    closes,
    maximize_window,
    minimize_window,
    minimizes,
    raise_window,
)


def test_the_mock_raises_the_window_and_keeps_each_close() -> None:
    raised, closing = RaiseWindow(), CloseWindow()
    events: list[Event] = []
    raise_window(raised, events.append)
    close_window(closing, events.append)
    assert events == [WindowRaised(raised)]
    assert closes[-1] is closing


def test_the_mock_keeps_each_minimize_and_answers_a_maximize_with_its_state() -> None:
    minimizing = MinimizeWindow()
    events: list[Event] = []
    minimize_window(minimizing, events.append)
    for on in (True, True, False, False, True):
        maximize_window(MaximizeWindow(on), events.append)
    assert events == [WindowResized(on) for on in (True, True, False, False, True)]
    assert minimizes[-1] is minimizing


@pytest.mark.parametrize("maximize", [True, False])
def test_closing_before_the_resize_is_reported_keeps_the_state_and_restore_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, maximize: bool
) -> None:
    reading, release, reported = threading.Event(), threading.Event(), threading.Event()
    run.saved(tmp_path, {"maximized": not maximize})

    class Delayed(run_test.Window):
        workers = ("maximized", "restored")

        def is_zoomed(self, hwnd: ctypes.c_void_p) -> int:
            if threading.current_thread() is not threading.main_thread():
                reading.set()
                release.wait(1)
            return super().is_zoomed(hwnd)

    def life(window: run_test.Window) -> None:
        window.before_show(maximized=not maximize)
        window.webview2_started()
        window.events.shown.set()
        reported.clear()
        if maximize:
            window.set_bounds(81, 43, 1170, 680)
            window.native.RestoreBounds = window.native.Bounds
            window.zoomed = True
            window.set_bounds(-8, -8, 1456, 868)
            window.events.maximized.set()
        else:
            window.zoomed = False
            window.events.restored.set()
        try:
            assert reading.wait(1)
            window.events.closing.set()
            assert not reported.is_set()
        finally:
            release.set()
        assert reported.wait(1)
        window.events.closed.set()
        assert run.opened(tmp_path)["x"] == (81 if maximize else 0)

    def reopen(window: run_test.Window) -> None:
        window.before_show(maximized=maximize)
        if maximize:
            window.zoomed = False
            window.events.restored.set()
        box = window.native.Bounds
        expected = (81, 43, 1170, 680) if maximize else (0, 0, 1334, 797)
        assert (box.X, box.Y, box.Width, box.Height) == expected

    with monkeypatch.context() as patch:
        patch.setattr(run_test, "Window", Delayed)
        run_test.lived(patch, tmp_path, life, reported.set)
    run_test.lived(monkeypatch, tmp_path, reopen)
