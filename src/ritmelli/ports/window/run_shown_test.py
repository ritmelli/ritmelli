import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.window import run
from ritmelli.ports.window.effects import CloseWindow, WindowResized, WindowShown
from ritmelli.ports.window.run_test import HWND, Window, lived, since_start


def test_a_browser_control_with_no_webview2_start_keeps_the_title_bar_and_tells_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "janela.json").write_bytes(b'{"maximizada": false}')
    events: list[Event] = []

    def life(window: Window) -> None:
        window.native.browser = SimpleNamespace(webview=SimpleNamespace())
        window.events.before_show.set()
        window.events.shown.set()
        window.events.maximized.set()
        run.close_window(CloseWindow(), events.append)

    assert since_start(lived(monkeypatch, tmp_path, life)) == ["destroy"]


def test_a_restore_that_comes_while_a_maximize_reads_windows_is_told_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "janela.json").write_bytes(b'{"maximizada": false}')

    class Telling(threading.Condition):
        def __enter__(self, *_: object, **__: object) -> bool:
            return self.acquire(blocking=False) or restoring.set() or self.acquire()

    reading, restoring, telling = threading.Event(), threading.Event(), Telling()

    def resized_by_the_holder(maximized: bool, /) -> WindowResized:
        telling.notify()
        return WindowResized(maximized)

    def held(window: Window, _hwnd: object) -> int:
        zoomed = int(window.zoomed)
        if zoomed and not reading.is_set():
            reading.set()
            restoring.wait(1)
        return zoomed

    def life(window: Window) -> None:
        window.events.before_show.set()
        window.webview2_started()
        window.zoomed = True
        maximizing = threading.Thread(target=window.events.maximized.set)
        maximizing.start()
        assert reading.wait(1)
        window.zoomed = False
        window.events.restored.set()
        restoring.set()
        maximizing.join(1)

    monkeypatch.setattr(Window, "is_zoomed", held)
    monkeypatch.setattr(run, "Lock", lambda: telling)
    monkeypatch.setattr(run, "WindowResized", resized_by_the_holder)
    assert since_start(lived(monkeypatch, tmp_path, life)) == [
        ("title bar off", HWND),
        WindowShown(True, False),
        WindowResized(True),
        WindowResized(False),
    ]
