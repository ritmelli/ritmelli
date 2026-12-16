import pytest

from ritmelli.ports.window import chromeless
from ritmelli.ports.window.corners_test import (
    HANDLE,
    PAINT_DELETIONS,
    VIEW,
    calls,
    check_uploads,
    desktop,
)


@pytest.mark.parametrize("case", ["popup", "dc", "bitmap", "select", "update", "move"])
def test_a_refused_tile_releases_its_resources(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    u, g, dwm, _ = desktop(monkeypatch, 96)
    u.IsWindowVisible.return_value = 1
    if case == "popup":
        u.CreateWindowExW.side_effect = [20, 21, 0]
    elif case == "dc":
        g.CreateCompatibleDC.side_effect = [71, 0]
    elif case == "bitmap":
        g.CreateBitmap.side_effect = [91, 0]
    elif case == "select":
        g.SelectObject.side_effect = [111, 91, 0]
    elif case == "update":
        u.UpdateLayeredWindow.side_effect = [1, 0]
    else:
        u.SetWindowPos.side_effect = [1, 1, 0]
    undo = chromeless.take_off_title_bar(HANDLE, VIEW)
    chromeless.subclasses[HANDLE](HANDLE, 0x47, 0, 0, 1, 0)
    created = 5 if case == "move" else 2 if case == "popup" else 3
    assert sorted(calls(u.DestroyWindow)) == [(20 + i,) for i in range(created)]
    if case in ("update", "move"):
        check_uploads(g, 2 if case == "update" else 4)
    else:
        assert calls(g.DeleteDC) == (
            [(71,)] if case in ("popup", "dc") else [(71,), (72,)]
        )
        bitmaps = [(91,), (92,)] if case == "select" else [(91,)]
        assert calls(g.DeleteObject) == [(obj,) for obj in PAINT_DELETIONS] + bitmaps
        assert u.UpdateLayeredWindow.call_count == 1
    assert calls(u.SetWindowRgn) == [(VIEW, 31, True), (VIEW, None, True)]
    assert calls(dwm.DwmSetWindowAttribute)[-1] == (HANDLE, 34, (0xFFFFFFFF,), 4)
    undo()
