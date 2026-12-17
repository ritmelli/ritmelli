import re
from pathlib import Path

import pytest

from ritmelli.ports.window import run
from ritmelli.ports.window.run_test import URL, Window, lived, opened_at

BASE_CSS = Path(__file__).parents[4] / "ui" / "src" / "base.css"
CENTERED_MINIMUM = ((640 - run.SMALLEST[0]) // 2, 0, *run.SMALLEST)


def test_the_window_opens_on_the_graphite_the_page_paints() -> None:
    css = BASE_CSS.read_text("utf-8")
    graphite = re.findall(r"--graphite:\s*(#[0-9A-Fa-f]{6})\s*;", css)
    assert [color.lower() for color in graphite] == [run.BACKGROUND]


@pytest.mark.parametrize(
    "case",
    [
        ((0, 0, 4096, 1728), 216, True, (547, 54, 3002, 1636), (2048, 101, 0)),
        ((0, 0, 2883, 1890), 216, True, (38, 56, 2807, 1794), (1441, 103, 0)),
        ((0, 0, 640, 480), 96, True, CENTERED_MINIMUM, (320, 22, 0)),
        ((60, 48, 2112, 1305), 144, False, (86, 84, 2000, 1195), (1086, 116, 0)),
    ],
)
def test_the_first_window_starts_maximized_unless_the_prototype_fits_with_room(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: tuple[run.Bounds, int, bool, run.Bounds, tuple[int, int, int]],
) -> None:
    work, dpi, maximized, bounds, point = case

    def life(window: Window) -> None:
        window.before_show(maximized=maximized)
        if maximized:
            window.zoomed = False
            window.events.restored.set()
        box = window.native.Bounds
        assert (box.X, box.Y, box.Width, box.Height) == bounds
        window.set_bounds(box.X, box.Y + 2, box.Width, box.Height)
        window.events.closing.set()

    def reopen(window: Window) -> None:
        assert window.before_show(maximized=False).Y == bounds[1] + 2

    lived(monkeypatch, tmp_path, life, work=work, dpi=dpi)
    done = lived(monkeypatch, tmp_path, reopen, work=work, dpi=dpi)
    assert done[1] == point


def test_a_partial_place_uses_the_defaults_and_keeps_a_drag_to_the_last_pixel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "janela.json").write_bytes(b'{"largura": 1000, "x": 43, "y": 51}')

    positions: list[tuple[int, int]] = []

    def life(window: Window) -> None:
        box = window.before_show(maximized=False)
        positions.append((box.X, box.Height))
        if len(positions) == 1:
            window.set_bounds(3839 - box.Width // 2, 2124, box.Width, box.Height)
        window.events.closing.set()

    work = (0, 0, 3840, 2076)
    done = lived(monkeypatch, tmp_path, life, work=work, dpi=168)
    tall = run.SIZE[1]
    assert done[2] == ("Ritmelli", URL, opened_at(1000, tall, 43, 51, maximized=False))
    assert run.opened(tmp_path)["maximized"] is False
    for dpi in (168, 96, 168):
        lived(monkeypatch, tmp_path, life, work=work, dpi=dpi, display=(3840, 2160))
    scaled = int(tall * 1.75)
    assert positions == [(75, scaled), (2964, scaled), (1694, tall), (2964, scaled)]
