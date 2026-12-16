import pytest

from ritmelli.ports.window import chromeless
from ritmelli.ports.window.corners_test import HANDLE, VIEW, attributes, calls, desktop


@pytest.mark.parametrize("case", ["style", "margin", "height", "key", "grip", "region"])
def test_native_corners(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    u, g, dwm, windows = desktop(monkeypatch, 96)
    u.IsWindowVisible.return_value = 1
    right = 899 if case == "margin" else 892
    u.page = (108, 50, right, 81 if case == "height" else 642)
    u.GetWindowLongW.return_value = 0x80000 if case == "style" else 0
    u.SetLayeredWindowAttributes.side_effect = [case != "key", 1]
    u.SetWindowRgn.side_effect = [case != "region"]
    undo = chromeless.take_off_title_bar(HANDLE, VIEW)
    windows.subclassed = case != "grip"
    proc = chromeless.subclasses[HANDLE]
    proc(HANDLE, 0x47, 0, 0, 1, 0)
    grip = case in ("grip", "region")
    assert u.CreateWindowExW.called == grip
    assert calls(u.DestroyWindow) == ([(20,)] if grip else [])
    assert u.SetWindowRgn.called == (case == "region")
    assert calls(g.DeleteObject) == ([(31,), (32,)] if case == "region" else [])
    if case != "style":
        assert attributes(dwm)[-1] == (HANDLE, 34, 0xFFFFFFFF, 4)
    proc(HANDLE, 0x82, 0, 0, 1, 0)
    undo()
    assert len(attributes(dwm)) == (0 if case == "style" else 2)
