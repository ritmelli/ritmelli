from pathlib import Path

import pytest

from ritmelli.ports.window import run
from ritmelli.ports.window.effects import CloseWindow
from ritmelli.ports.window.run_test import Window, lived


def test_first_open_at_100_percent_centers_the_visible_frame_in_physical_pixels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bounds: list[tuple[int, int, int, int, bool]] = []

    def life(window: Window) -> None:
        box = window.native.Bounds
        bounds.append((box.X, box.Y, box.Width, box.Height, window.zoomed))

    lived(monkeypatch, tmp_path, life, work=(0, 0, 1440, 852), dpi=96)
    x, y, width, height, zoomed = bounds[0]
    visible_left, visible_right = x + 7, x + width - 7
    visible_top, visible_bottom = y, y + height - 7
    assert not zoomed
    assert (visible_right - visible_left, visible_bottom - visible_top) == (1320, 790)
    assert (visible_left + visible_right) / 2 == 720
    assert (visible_top + visible_bottom) / 2 == 426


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
