import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from ritmelli.diagnostics import uncaught
from ritmelli.diagnostics.calls import Record
from ritmelli.kernel import Event
from ritmelli.ports.window import run
from ritmelli.ports.window.effects import CloseWindow, WindowResized, WindowShown
from ritmelli.ports.window.run_test import HWND, Window, lived, since_start


def test_a_control_with_no_start_keeps_the_title_bar_tells_nothing_and_leaves_one_fault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[Record]
) -> None:
    (tmp_path / "janela.json").write_bytes(b'{"maximizada": false}')
    events: list[Event] = []

    def life(window: Window) -> None:
        window.native.browser = SimpleNamespace(webview=SimpleNamespace())
        window.events.before_show.set()
        window.events.shown.set()
        window.events.maximized.set()
        run.close_window(CloseWindow(), events.append)

    with uncaught.heard():
        assert since_start(lived(monkeypatch, tmp_path, life)) == ["destroy"]
    assert len(recorded) == 1


def test_a_restore_that_comes_while_a_maximize_reads_windows_is_told_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "janela.json").write_bytes(b'{"maximizada": false}')

    class Telling(threading.Condition):
        def __enter__(self, *_: object, **__: object) -> bool:
            return self.acquire(blocking=False) or restoring.set() or self.acquire()

    reading, restoring, telling = threading.Event(), threading.Event(), Telling()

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
    assert since_start(lived(monkeypatch, tmp_path, life, telling.notify)) == [
        ("title bar off", HWND),
        WindowShown(True, False),
        WindowResized(True),
        WindowResized(False),
    ]


@pytest.mark.parametrize(
    "case",
    [
        (120, 1920, 1048, 9, (0, 1)),
        (168, 2736, 1740, 12, (0, 4)),
        (192, 2736, 1676, 14, (0, 0)),
        (216, 4096, 2052, 16, (2, 2)),
    ],
)
def test_the_window_opens_centered_and_keeps_its_bounds_after_restore_and_drag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: tuple[int, int, int, int, tuple[int, int]],
) -> None:
    dpi, right, bottom, border, move = case
    scale = dpi / 96

    def life(window: Window) -> None:
        launch = len(closed)
        box = window.before_show(maximized=launch == 1)
        if not launch:
            width, height = box.Width - 2 * border, box.Height - border
            assert abs(box.X + box.Width / 2 - right / 2) <= 1
            assert abs(box.Y + height / 2 - bottom / 2) <= 1
            assert (width, height) == (round(1320 * scale), round(790 * scale))
            window.zoomed = True
            window.events.maximized.set()
        else:
            if launch == 1:
                window.zoomed = False
                window.events.restored.set()
            assert window.native.Bounds == closed[-1]
        if launch == 3:
            window.set_bounds(box.X + move[0], box.Y + move[1], box.Width, box.Height)
        closed.append(window.native.Bounds)
        window.events.closing.set()
        place = run.opened(tmp_path)
        assert place["maximized"] is window.zoomed
        assert {"x", "y", "width", "height"} <= place.keys()

    closed: list[SimpleNamespace] = []
    for _ in range(7):
        lived(monkeypatch, tmp_path, life, work=(0, 0, right, bottom), dpi=dpi)
