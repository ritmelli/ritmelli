import ctypes
from ctypes.wintypes import RECT
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.ports.window import chromeless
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
    u, g, dwm = Mock(), Mock(), Mock()
    libs = {"comctl32": windows, "shell32": windows, "gdi32": g, "dwmapi": dwm}
    users = iter([windows, u])

    def load(name: str) -> object:
        return next(users) if name == "user32" else libs[name]

    mp.setattr(ctypes, "WinDLL", load)
    u.page = (108, 50, 892, 642)

    def rect(hwnd: Any, p: Any) -> int:
        box = {HANDLE: RESTORED, VIEW: u.page}[hwnd.value]
        ctypes.cast(p, ctypes.POINTER(RECT))[0] = RECT(*box)
        return 1

    u.GetWindowRect.side_effect = rect
    u.GetDpiForWindow.return_value = dpi
    for f in (u.IsZoomed, u.IsIconic, u.IsWindowVisible):
        f.return_value = 0
    u.GetWindowLongW.return_value = 0
    dwm.DwmSetWindowAttribute.return_value = 0
    u.CreateWindowExW.side_effect = range(20, 40)
    u.GetDCEx.return_value = 30
    g.CreateRectRgn.side_effect = range(31, 50)
    g.CreateSolidBrush.side_effect = int
    u.SetWindowRgn.side_effect = [1, 0, 1, 1, 1, 1, 1]
    return u, g, dwm, windows


def check_cut(u: Mock, g: Mock, dwm: Mock, r: int, windows: Windows) -> None:
    hook, grip, data = windows.called[-1]
    proc = chromeless.subclasses[HANDLE]
    assert proc(20, 0x84, 0, 0, 1, 0) == 14
    assert proc(20, 1, 0, 0, 1, 0) == 2
    u.SendMessageW.return_value = 77
    assert proc(20, 0xA1, 14, 89, 1, 0) == 77
    assert calls(u.SendMessageW) == [(HANDLE, 0xA1, 14, 89)]
    assert isinstance(grip, ctypes.c_void_p)
    assert (hook, grip.value, data) == ("SetWindowSubclass", 20, 0)
    assert attributes(dwm) == [(HANDLE, 34, 0xFFFFFFFE, 4)]
    assert calls(u.SetWindowLongW) == [(HANDLE, -20, 0x80000)]
    key = (HANDLE, 0x2FF01, 255, 1)
    assert calls(u.SetLayeredWindowAttributes) == [key, (20, 0, 1, 2)]
    for f in (u.GetDCEx, u.CreateWindowExW, g.CreateSolidBrush, g.CreateRectRgn):
        assert f.restype is ctypes.c_void_p
    assert calls(g.DeleteObject) == [(32,), (33,), (0x2FF01,), (0x1A0F0A,)]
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
        (30, (0, 0, 800, 600), 0x1A0F0A),
        (30, (7, 0, 793, 593), 0x2FF01),
    ]


@pytest.mark.parametrize("dpi,r", [(96, 16), (144, 24)])
def test_window_corners(monkeypatch: pytest.MonkeyPatch, dpi: int, r: int) -> None:
    u, g, dwm, windows = desktop(monkeypatch, dpi)
    undo = chromeless.take_off_title_bar(HANDLE, VIEW)
    proc = chromeless.subclasses[HANDLE]

    def send(msg: int = 0x47) -> int:
        return proc(HANDLE, msg, 0, 0, 1, 0)

    send(15)
    send()
    assert not u.GetDCEx.called and not u.CreateWindowExW.called
    u.IsWindowVisible.return_value = 1

    def move(*args: Any) -> int:
        return send(15)

    u.SetWindowPos.side_effect = move
    assert send() == 142
    check_cut(u, g, dwm, r, windows)
    send()
    assert u.SetWindowRgn.call_count == 1
    assert send(0x84) == 264 and u.GetDCEx.call_count == 1
    send(15)
    assert u.GetDCEx.call_count == 2
    u.IsZoomed.return_value = 1
    send()
    assert u.GetWindowRgn.call_count == 2
    assert calls(u.SetWindowRgn)[1:] == [(VIEW, None, True)] * 2
    assert calls(u.InvalidateRect) == [(HANDLE, None, True)]
    u.IsZoomed.return_value = 0
    send()
    assert calls(u.SetWindowRgn)[-1] == (VIEW, 36, True)
    u.GetDpiForWindow.return_value = 336
    u.page = (108, 50, 898, 162)
    send()
    assert calls(u.CreateWindowExW)[-1][6:8] == (1, 56)
    u.GetWindowLongW.return_value = 0x80002
    undo()
    send()
    assert calls(u.GetWindowLongW) == [(HANDLE, -20)] * 2
    assert calls(u.SetWindowLongW)[-1] == (HANDLE, -20, 2)
    assert calls(u.DestroyWindow) == [(20,), (21,), (22,)]
    assert calls(u.SetWindowRgn)[-1] == (VIEW, None, True)
    assert attributes(dwm)[-1] == (HANDLE, 34, 0xFFFFFFFF, 4)


def test_region_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    u, g, dwm, _ = desktop(monkeypatch, 96)
    u.IsWindowVisible.return_value = 1
    u.SetWindowRgn.side_effect = [0]
    undo = chromeless.take_off_title_bar(HANDLE, VIEW)
    proc = chromeless.subclasses[HANDLE]
    proc(HANDLE, 0x47, 0, 0, 1, 0)
    assert calls(g.DeleteObject) == [(31,), (32,)]
    assert calls(u.DestroyWindow) == [(20,)]
    assert attributes(dwm)[-1] == (HANDLE, 34, 0xFFFFFFFF, 4)
    proc(HANDLE, 0x82, 0, 0, 1, 0)
    undo()
    assert len(attributes(dwm)) == 2


@pytest.mark.parametrize(
    "style,right,bottom", [(0x80000, 892, 642), (0, 899, 642), (0, 892, 81)]
)
def test_native_corners(
    monkeypatch: pytest.MonkeyPatch, style: int, right: int, bottom: int
) -> None:
    u, _, dwm, _ = desktop(monkeypatch, 96)
    u.IsWindowVisible.return_value = 1
    u.page = (108, 50, right, bottom)
    u.GetWindowLongW.return_value = style
    chromeless.take_off_title_bar(HANDLE, VIEW)
    chromeless.subclasses[HANDLE](HANDLE, 0x47, 0, 0, 1, 0)
    assert not u.CreateWindowExW.called and not u.DestroyWindow.called
    assert len(attributes(dwm)) == (0 if style else 2)
