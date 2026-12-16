import json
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
    ("work", "size"),
    [
        ((0, 0, 1366, 728), (1334, 735)),
        ((0, 0, 1280, 900), (1294, 797)),
        ((0, 0, 640, 480), run.SMALLEST),
    ],
)
def test_a_small_work_area_opens_maximized_and_restores_to_what_fits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    work: tuple[int, int, int, int],
    size: tuple[int, int],
) -> None:
    def life(window: Window) -> None:
        window.before_show(maximized=True)
        window.zoomed = False
        window.events.restored.set()
        box = window.native.Bounds
        assert (box.Width, box.Height) == size
        window.events.closing.set()

    lived(monkeypatch, tmp_path, life, work=work)
    assert json.loads((tmp_path / "janela.json").read_bytes())["maximizada"] is False


def test_an_offset_work_area_that_fits_exactly_opens_unmaximized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def life(window: Window) -> None:
        box = window.before_show(maximized=False)
        assert (box.X, box.Y, box.Width, box.Height) == (50, 48, 2000, 1195)

    lived(monkeypatch, tmp_path, life, work=(60, 48, 2040, 1233), dpi=144)


def test_a_saved_place_without_height_or_maximized_uses_the_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "janela.json"
    file.write_bytes(b'{"largura": 1000, "x": 43, "y": 51}')

    def life(window: Window) -> None:
        assert window.before_show(maximized=False).Height == 1395
        window.events.closing.set()

    done = lived(monkeypatch, tmp_path, life, dpi=168)
    assert done[2] == ("Ritmelli", URL, opened_at(1000, 797, 43, 51, maximized=False))
    assert json.loads(file.read_bytes())["maximizada"] is False
