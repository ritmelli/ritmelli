import pytest

from ritmelli.ports.window import chromeless
from ritmelli.ports.window.corners_test import HANDLE, VIEW, calls, desktop


@pytest.mark.parametrize("case", ["popup", "dc", "bitmap", "select", "update"])
def test_a_refused_tile_releases_its_resources(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    u, g, dwm, _ = desktop(monkeypatch, 96)
    u.IsWindowVisible.return_value = 1
    u.CreateWindowExW.side_effect = [20, 21, 0 if case == "popup" else 22]
    g.CreateCompatibleDC.side_effect = [71, 0 if case == "dc" else 72]
    g.CreateBitmap.side_effect = [91, 0 if case == "bitmap" else 92]
    g.SelectObject.side_effect = [111, 91, 0 if case == "select" else 112, 92]
    u.UpdateLayeredWindow.side_effect = [1, 0]
    undo = chromeless.take_off_title_bar(HANDLE, VIEW)
    chromeless.subclasses[HANDLE](HANDLE, 0x47, 0, 0, 1, 0)
    destroyed = [(20,), (21,)] if case == "popup" else [(20,), (21,), (22,)]
    assert sorted(calls(u.DestroyWindow)) == destroyed
    assert calls(g.DeleteDC) == ([(71,)] if case in ("popup", "dc") else [(71,), (72,)])
    bitmaps = [(91,), (92,)] if case in ("select", "update") else [(91,)]
    assert calls(g.DeleteObject) == [(32,), (33,), (52,), (51,), *bitmaps]
    assert u.UpdateLayeredWindow.call_count == (2 if case == "update" else 1)
    if case == "update":
        assert calls(g.SelectObject)[-1] == (72, 112)
    assert calls(u.SetWindowRgn) == [(VIEW, 31, True), (VIEW, None, True)]
    assert calls(dwm.DwmSetWindowAttribute)[-1] == (HANDLE, 34, (0xFFFFFFFF,), 4)
    undo()
