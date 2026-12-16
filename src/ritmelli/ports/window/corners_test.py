import ctypes
from ctypes.wintypes import RECT
from functools import partial
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.ports.window import chromeless, run
from ritmelli.ports.window.chromeless_test import HANDLE, RESTORED, Windows, stand_in

VIEW = 12


def calls(f: Mock) -> list[tuple[Any, ...]]:
    return [tuple(getattr(a, "value", a) for a in c.args) for c in f.call_args_list]


def attributes(dwm: Mock) -> list[tuple[int, int, int, int]]:
    return [
        (h, k, ctypes.cast(v, ctypes.POINTER(ctypes.c_uint))[0], n)
        for h, k, v, n in calls(dwm.DwmSetWindowAttribute)
    ]


def desktop(mp: pytest.MonkeyPatch, dpi: int) -> tuple[Mock, Mock, Mock, Windows]:
    windows = stand_in(mp, RESTORED, zoomed=False, autohide=None)
    u, g, dwm = Mock(page=(108, 50, 892, 642)), Mock(), Mock()
    libs = {"comctl32": windows, "shell32": windows, "gdi32": g, "dwmapi": dwm}
    users = iter([windows, u])

    def load(name: str) -> object:
        return next(users) if name == "user32" else libs[name]

    mp.setattr(ctypes, "WinDLL", load)

    def rect(hwnd: Any, p: Any) -> int:
        box = {HANDLE: windows.window, VIEW: u.page}[hwnd.value]
        ctypes.cast(p, ctypes.POINTER(RECT))[0] = RECT(*box)
        return 1

    u.GetWindowRect.side_effect = rect
    u.GetDpiForWindow.return_value = dpi
    for f in (u.IsZoomed, u.IsIconic, u.IsWindowVisible, u.GetWindowLongW):
        f.return_value = 0
    dwm.DwmSetWindowAttribute.return_value = 0
    u.CreateWindowExW.side_effect = range(20, 40)
    u.GetDCEx.return_value = 30
    g.CreateRectRgn.side_effect = range(31, 50)
    g.CreateSolidBrush.side_effect = range(51, 70)
    u.SetWindowRgn.return_value = 1
    return u, g, dwm, windows


def check_cut(u: Mock, g: Mock, dwm: Mock, r: int, windows: Windows) -> None:
    hook, grip, data = windows.called[-1]
    assert (proc := windows.procedure) is not None
    assert proc(20, 0x84, 0, 0, 1, 0) == 14
    assert proc(20, 1, 0, 0, 1, 0) == 2
    u.SendMessageW.return_value = 77
    assert proc(20, 0xA1, 14, 89, 1, 0) == 77
    assert calls(u.SendMessageW) == [(HANDLE, 0xA1, 14, 89)]
    assert isinstance(grip, ctypes.c_void_p)
    assert (hook, grip.value, data) == ("SetWindowSubclass", 20, 0)
    assert attributes(dwm) == [(HANDLE, 34, 0xFFFFFFFE, 4)]
    assert calls(u.SetWindowLongW) == [(HANDLE, -20, 0x80000)]
    (background,), (key,) = calls(g.CreateSolidBrush)
    rgb = bytes.fromhex(run.BACKGROUND[1:])
    assert key != background == int.from_bytes(rgb, "little")
    assert calls(u.SetLayeredWindowAttributes) == [(HANDLE, key, 255, 1), (20, 0, 1, 2)]
    for f in (u.GetDCEx, u.CreateWindowExW, g.CreateSolidBrush, g.CreateRectRgn):
        assert f.restype is ctypes.c_void_p
    assert calls(g.DeleteObject) == [(32,), (33,), (52,), (51,)]
    assert calls(u.ReleaseDC) == [(HANDLE, 30)]
    assert calls(u.GetWindowRgn) == [(VIEW, 33)]
    for f in (u.IsZoomed, u.IsIconic, u.IsWindowVisible, u.GetDpiForWindow):
        assert set(calls(f)) == {(HANDLE,)}
    assert calls(u.CreateWindowExW) == [
        (0x8080080, "STATIC", None, 0x80000000, 0, 0, 7, r, HANDLE, None, None, None)
    ]
    assert calls(u.SetWindowPos) == [(20, None, 893, 50, 0, 0, 0x55)]
    assert calls(g.CreateRectRgn) == [(0, 0, 784, 592), (0, 0, 0, 0), (0, 0, 0, 0)]
    strips = calls(g.SetRectRgn)
    cuts = (
        [12, 9, 7, 6, 5, 4, 3, 2, 2]
        if r == 16
        else [19, 16, 13, 12, 10, 9, 8, 7, 6, 5, 4, 4, 3, 2, 2, 2]
    )
    assert strips == [
        (32, left, top, left + cut, top + 1)
        for y, cut in enumerate(cuts)
        for top in (y, 592 - y)
        for left in (-1, 785 - cut)
    ]
    assert calls(g.CombineRgn) == [(31, 31, 32, 4)] * len(strips)
    assert calls(u.SetWindowRgn) == [(VIEW, 31, True)]
    assert calls(u.GetDCEx) == [(HANDLE, None, 3)]
    assert calls(g.OffsetRgn) == [(33, 8, 0)]
    assert calls(g.ExtSelectClipRgn) == [(30, 33, 4)]

    def bounds(p: Any) -> tuple[int, int, int, int]:
        box = ctypes.cast(p, ctypes.POINTER(RECT)).contents
        return box.left, box.top, box.right, box.bottom

    assert [(dc, bounds(p), brush) for dc, p, brush in calls(u.FillRect)] == [
        (30, (0, 0, 800, 600), 51),
        (30, (7, 0, 793, 593), 52),
    ]


@pytest.mark.parametrize("dpi,r", [(96, 16), (144, 24)])
def test_window_corners(monkeypatch: pytest.MonkeyPatch, dpi: int, r: int) -> None:
    u, g, dwm, windows = desktop(monkeypatch, dpi)
    undo = chromeless.take_off_title_bar(HANDLE, VIEW)
    proc = chromeless.subclasses[HANDLE]

    def send(msg: int = 0x47, *_: Any) -> int:
        return proc(HANDLE, msg, 0, 0, 1, 0)

    assert send(15) == 30 and send() == 142
    assert not u.GetDCEx.called and not u.CreateWindowExW.called
    u.IsWindowVisible.return_value = 1
    u.SetWindowPos.side_effect = partial(send, 15)
    assert send() == 142
    check_cut(u, g, dwm, r, windows)
    windows.window, u.page = (100, 60, 900, 660), (108, 60, 892, 652)
    assert send() == 142 and calls(u.SetWindowPos)[-1][2:4] == (893, 60)
    assert u.SetWindowRgn.call_count == 1
    assert send(0x84) == 264 and u.GetDCEx.call_count == 1
    assert send(15) == 30 and u.GetDCEx.call_count == 2
    u.SetWindowRgn.side_effect = [0, 1]
    u.IsZoomed.return_value = 1
    send()
    assert u.GetWindowRgn.call_count == 2 and g.CreateSolidBrush.call_count == 5
    assert calls(u.SetWindowRgn)[1:] == [(VIEW, None, True)] * 2
    assert calls(u.InvalidateRect) == [(HANDLE, None, True)]
    u.SetWindowRgn.side_effect = None
    u.IsZoomed.return_value = 0
    windows.window, u.page = (100, 60, 900, 130), (108, 60, 892, 122)
    assert send() == 142 and calls(u.SetWindowRgn)[-1] == (VIEW, 35, True)
    windows.window, u.page = (100, 60, 900, 180), (108, 60, 892, 172)
    assert send() == 142 and calls(g.CreateRectRgn)[-3] == (0, 0, 784, 112)
    assert calls(u.SetWindowRgn)[-1] == (VIEW, 38, True)
    windows.window = (106, 60, 894, 174)
    assert send() == 142 and calls(u.CreateWindowExW)[-1][6:8] == (1, r)
    u.GetDpiForWindow.return_value = 336
    assert send() == 142 and calls(u.CreateWindowExW)[-1][6:8] == (1, 56)
    u.GetWindowLongW.return_value = 0x80002
    undo()
    assert send() == 142 and calls(u.GetWindowLongW) == [(HANDLE, -20)] * 2
    assert calls(u.SetWindowLongW)[-1] == (HANDLE, -20, 2)
    assert calls(u.DestroyWindow) == [(20,), (21,), (22,), (23,)]
    assert calls(u.SetWindowRgn)[-1] == (VIEW, None, True)
    assert attributes(dwm)[-1] == (HANDLE, 34, 0xFFFFFFFF, 4)
