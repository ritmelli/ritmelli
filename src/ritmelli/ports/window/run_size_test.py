from pathlib import Path

import pytest

from ritmelli.ports.window.run_test import URL, lived, opened_at


@pytest.mark.parametrize(
    ("work", "width", "height"),
    [
        ((0, 0, 1366, 728), 1334, 735),
        ((0, 0, 1280, 900), 1294, 797),
        ((0, 0, 640, 480), 720, 540),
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


@pytest.mark.parametrize(
    ("work", "dpi", "x", "y"),
    [
        ((60, 48, 2220, 1326), 144, 93, 63),
        ((0, 0, 1320, 790), 96, -7, 0),
    ],
)
def test_a_scaled_or_offset_work_area_centers_the_visible_window_in_logical_pixels(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    work: tuple[int, int, int, int],
    dpi: int,
    x: int,
    y: int,
) -> None:
    done = lived(monkeypatch, tmp_path, lambda _w: None, work=work, dpi=dpi)
    assert done[1] == (
        "Ritmelli",
        URL,
        opened_at(1334, 797, x, y, maximized=False),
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
        opened_at(1334, 797, None, None, maximized=True),
    )
    sized = tmp_path / "sized"
    sized.mkdir()
    (sized / "janela.json").write_bytes(b'{"largura": 1000, "altura": 700}')
    assert lived(monkeypatch, sized, lambda _w: None)[0] == (
        "Ritmelli",
        URL,
        opened_at(1000, 700, None, None, maximized=False),
    )
