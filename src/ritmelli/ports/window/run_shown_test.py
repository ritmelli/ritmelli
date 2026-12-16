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
    "work",
    [(0, 0, 2736, 1740), (0, 0, 2735, 1742)],
)
def test_first_open_at_175_percent_centers_within_one_physical_pixel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, work: tuple[int, int, int, int]
) -> None:
    bounds: list[tuple[int, int, int, int]] = []

    def life(window: Window) -> None:
        box = window.native.Bounds
        bounds.append((box.X, box.Y, box.Width, box.Height))

    lived(monkeypatch, tmp_path, life, work=work, dpi=168)
    x, y, width, _height = bounds[0]
    center_x = x + width / 2
    center_y = y + int(790 * 1.75) / 2
    assert abs(center_x - (work[0] + work[2]) / 2) <= 1
    assert abs(center_y - (work[1] + work[3]) / 2) <= 1


def test_closing_and_reopening_at_125_percent_keeps_physical_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[tuple[int, int, int, int]] = []

    def life(window: Window) -> None:
        box = window.native.Bounds
        opened.append((box.X, box.Y, box.Width, box.Height))
        window.events.shown.set()
        run.close_window(CloseWindow(), lambda _event: None)

    for _ in range(4):
        lived(monkeypatch, tmp_path, life, work=(0, 0, 1920, 1020), dpi=120)
    first_x, first_y, first_width, first_height = opened[0]
    for x, y, width, height in opened[1:]:
        assert abs(x + width - (first_x + first_width)) <= 1
        assert abs(y + height - (first_y + first_height)) <= 1
        assert abs(width - first_width) <= 1
        assert abs(height - first_height) <= 1


def test_exact_fit_at_175_percent_keeps_negative_physical_x_centered_on_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[tuple[int, int, int, int]] = []

    def life(window: Window) -> None:
        box = window.native.Bounds
        opened.append((box.X, box.Y, box.Width, box.Height))
        window.events.shown.set()
        run.close_window(CloseWindow(), lambda _event: None)

    for _ in range(3):
        lived(monkeypatch, tmp_path, life, work=(0, 0, 2310, 1383), dpi=168)
    first_x, _first_y, first_width, _first_height = opened[0]
    assert abs(first_x + first_width / 2 - 1155) <= 1
    assert opened[1:] == [opened[0], opened[0]]
