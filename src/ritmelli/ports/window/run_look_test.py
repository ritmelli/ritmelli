import json
import re
from pathlib import Path

import pytest

from ritmelli.ports.window import run
from ritmelli.ports.window.run_test import URL, lived, opened_at

BASE_CSS = Path(__file__).parents[4] / "ui" / "src" / "base.css"


def test_the_window_opens_on_the_graphite_the_page_paints() -> None:
    css = BASE_CSS.read_text("utf-8")
    graphite = re.findall(r"--graphite:\s*(#[0-9A-Fa-f]{6})\s*;", css)
    assert [color.lower() for color in graphite] == [run.BACKGROUND]


@pytest.mark.parametrize(
    ("work", "width", "height"),
    [
        ((0, 0, 1366, 728), 1334, 735),
        ((0, 0, 1280, 900), 1294, 797),
        ((0, 0, 640, 480), *run.SMALLEST),
    ],
)
def test_a_small_work_area_opens_maximized_and_restores_to_what_fits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    work: tuple[int, int, int, int],
    width: int,
    height: int,
) -> None:
    done = lived(monkeypatch, tmp_path, lambda _w: None, work=work)
    assert done[1] == (
        "Ritmelli",
        URL,
        opened_at(width, height, None, None, maximized=True),
    )


def test_a_scaled_and_offset_work_area_centers_the_visible_window_in_logical_pixels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = lived(
        monkeypatch, tmp_path, lambda _w: None, work=(60, 48, 2040, 1233), dpi=144
    )
    assert done[1] == (
        "Ritmelli",
        URL,
        opened_at(1334, 797, 33, 32, maximized=False),
    )


def test_a_partial_saved_place_fills_missing_size_or_maximized_from_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    maximized = tmp_path / "maximized"
    maximized.mkdir()
    (maximized / "janela.json").write_bytes(b'{"maximizada": true}')
    assert lived(monkeypatch, maximized, lambda _w: None)[0] == (
        "Ritmelli",
        URL,
        opened_at(*run.SIZE, None, None, maximized=True),
    )
    sized = tmp_path / "sized"
    sized.mkdir()
    (sized / "janela.json").write_bytes(b'{"largura": 1000, "altura": 700}')
    assert lived(monkeypatch, sized, lambda w: w.events.closing.set())[0] == (
        "Ritmelli",
        URL,
        opened_at(1000, 700, None, None, maximized=False),
    )
    assert json.loads((sized / "janela.json").read_bytes())["maximizada"] is False
