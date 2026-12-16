import re
from pathlib import Path

import pytest

from ritmelli.ports.window import run
from ritmelli.ports.window.run_test import URL, Window, lived, opened_at

BASE_CSS = Path(__file__).parents[4] / "ui" / "src" / "base.css"


def test_the_window_opens_on_the_graphite_the_page_paints() -> None:
    css = BASE_CSS.read_text("utf-8")
    graphite = re.findall(r"--graphite:\s*(#[0-9A-Fa-f]{6})\s*;", css)
    assert [color.lower() for color in graphite] == [run.BACKGROUND]


@pytest.mark.parametrize(
    "case",
    [
        ((0, 0, 4096, 1728), 216, True, (547, 0, 3002, 1744)),
        ((0, 0, 2880, 1812), 216, True, (-16, 17, 2912, 1794)),
        ((0, 0, 640, 480), 96, True, (-40, 0, 720, 540)),
        ((60, 48, 2040, 1233), 144, False, (50, 48, 2000, 1195)),
    ],
)
def test_only_a_work_area_smaller_than_the_prototype_starts_maximized(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: tuple[run.Bounds, int, bool, run.Bounds],
) -> None:
    work, dpi, maximized, bounds = case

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

    for step in (life, reopen):
        lived(monkeypatch, tmp_path, step, work=work, dpi=dpi)


def test_a_partial_place_uses_the_defaults_and_keeps_a_drag_to_the_last_pixel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "janela.json").write_bytes(b'{"largura": 1000, "x": 43, "y": 51}')

    positions: list[tuple[int, int]] = []

    def life(window: Window) -> None:
        box = window.before_show(maximized=False)
        positions.append((box.X, box.Height))
        if len(positions) == 1:
            window.set_bounds(3839 - box.Width // 2, box.Y, box.Width, box.Height)
        window.events.closing.set()

    work = (0, 0, 3840, 2076)
    done = lived(monkeypatch, tmp_path, life, work=work, dpi=168)
    assert done[2] == ("Ritmelli", URL, opened_at(1000, 797, 43, 51, maximized=False))
    assert run.opened(tmp_path)["maximized"] is False
    lived(monkeypatch, tmp_path, life, work=work, dpi=168, display=(3840, 2160))
    lived(monkeypatch, tmp_path, life, work=work)
    assert positions == [(75, 1394), (2964, 1394), (1694, 797)]
