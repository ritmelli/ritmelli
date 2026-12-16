import pytest

from ritmelli.ports.window import chromeless
from ritmelli.ports.window.corners_test import (
    HANDLE,
    VIEW,
    calls,
    check_refusal,
    desktop,
)


@pytest.mark.parametrize("case", ["key", "alpha", "grip", "region", "move"])
def test_native_corners(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    check_refusal(monkeypatch, case)


def test_a_refused_tile_move_removes_the_whole_rim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    u, _, dwm, _ = desktop(monkeypatch, 96)
    u.IsWindowVisible.return_value = 1
    u.SetWindowPos.side_effect = [1, 1, 0]
    undo = chromeless.take_off_title_bar(HANDLE, VIEW)
    chromeless.subclasses[HANDLE](HANDLE, 0x47, 0, 0, 1, 0)
    assert sorted(calls(u.DestroyWindow)) == [(i,) for i in range(20, 25)]
    assert calls(u.SetWindowRgn) == [(VIEW, 31, True), (VIEW, None, True)]
    assert calls(dwm.DwmSetWindowAttribute)[-1] == (HANDLE, 34, (0xFFFFFFFF,), 4)
    undo()
