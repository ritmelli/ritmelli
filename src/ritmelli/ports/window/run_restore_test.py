import ctypes
from pathlib import Path

import pytest

from ritmelli.ports.window import chromeless
from ritmelli.ports.window.chromeless_test import HANDLE, RESTORED, stand_in
from ritmelli.ports.window.run_test import Window, expect_bounds, lived


@pytest.mark.parametrize(
    ("dpi", "work", "expected"),
    [
        (96, (0, 0, 1440, 852), (53, 31, 1334, 797)),
        (120, (0, 0, 1920, 1020), (126, 30, 1668, 969)),
    ],
)
def test_restore_replaces_a_too_tall_saved_window_and_keeps_the_new_bounds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    dpi: int,
    work: tuple[int, int, int, int],
    expected: tuple[int, int, int, int],
) -> None:
    (tmp_path / "janela.json").write_bytes(
        b'{"largura": 1280, "altura": 820, "x": 156, "y": 156, "maximizada": true}'
    )

    def life(window: Window) -> None:
        window.before_show(maximized=True)
        box = window.native.RestoreBounds
        assert (box.X, box.Y, box.Width, box.Height) == expected
        window.events.closing.set()

    lived(monkeypatch, tmp_path, life, dpi=dpi, work=work)
    lived(monkeypatch, tmp_path, life, dpi=dpi, work=(0, 0, 1920, 1080))


def test_a_saved_window_that_fits_keeps_its_size_and_position(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "janela.json").write_bytes(
        b'{"largura": 1100, "altura": 700, "x": 200, "y": 85, "maximizada": true}'
    )

    def life(window: Window) -> None:
        box = window.before_show(maximized=True)
        assert (box.X, box.Y, box.Width, box.Height) == (200, 85, 1100, 700)
        window.zoomed = False
        window.events.restored.set()
        window.set_bounds(35, 85, 1370, 700)
        window.events.closing.set()

    def resize(window: Window) -> None:
        box = window.before_show(maximized=False)
        assert (box.X, box.Y, box.Width, box.Height) == (35, 85, 1370, 700)
        window.set_bounds(80, 10, 1280, 820)
        window.events.closing.set()

    lived(monkeypatch, tmp_path, life)
    lived(monkeypatch, tmp_path, resize)
    lived(monkeypatch, tmp_path, expect_bounds((53, 31, 1334, 797), maximized=False))


def test_the_first_restore_leaves_room_on_all_four_sides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    life = expect_bounds((17, 24, 1332, 687), maximized=True)
    lived(monkeypatch, tmp_path, life, work=(0, 0, 1366, 728))


def test_a_window_too_wide_for_its_monitor_stays_on_it_and_stays_restored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "janela.json").write_bytes(
        b'{"largura": 1260, "altura": 700, "x": -1270, "y": 50, "maximizada": false}'
    )

    def life(window: Window) -> None:
        box = window.before_show(maximized=False)
        assert (box.X, box.Y, box.Width, box.Height) == (-1263, 75, 1246, 797)
        window.set_bounds(-1200, 50, 1100, 820)
        window.native.RestoreBounds = window.native.Bounds
        window.zoomed = True
        window.events.maximized.set()
        window.events.closing.set()

    lived(
        monkeypatch,
        tmp_path,
        life,
        work=(-1280, 20, 0, 920),
        primary=(0, 0, 1920, 1020),
    )
    lived(monkeypatch, tmp_path, expect_bounds((53, 31, 1334, 797), maximized=True))


def test_only_the_nested_resize_during_restore_skips_the_title_bar_height(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = stand_in(monkeypatch, RESTORED, zoomed=False, autohide=None)
    default = windows.DefSubclassProc
    flags: list[int] = []

    def resize() -> int:
        position = (ctypes.c_int * 10)()
        position[6:9] = (1334, 828, 0x16)
        assert procedure(HANDLE, 0x46, 0, ctypes.addressof(position), 1, 0) == 0x8C
        return position[8]

    def winforms(window: int, message: int, wparam: int, lparam: int) -> int:
        if message == 0x47:
            limits = (ctypes.c_int * 10)()
            procedure(HANDLE, 0x24, 0, ctypes.addressof(limits), 1, 0)
            assert not any(limits)
            flags.append(resize())
        return default(window, message, wparam, lparam)

    monkeypatch.setattr(windows, "DefSubclassProc", winforms)
    chromeless.take_off_title_bar(HANDLE, 0)
    procedure = chromeless.subclasses[HANDLE]
    position = (ctypes.c_int * 10)()
    for state, expected in (
        ("normal", 0x16),
        ("maximized", 0x16),
        ("maximized", 0x16),
        ("normal", 0x17),
        ("minimized", 0x16),
        ("normal", 0x17),
        ("minimized", 0x16),
        ("maximized", 0x16),
        ("normal", 0x17),
    ):
        windows.zoomed = state == "maximized"
        windows.minimized = state == "minimized"
        assert resize() == 0x16
        assert procedure(HANDLE, 0x47, 0, ctypes.addressof(position), 1, 0) == 0x8E
        assert flags == [expected]
        flags.clear()
    assert resize() == 0x16
