import ctypes
from ctypes.wintypes import POINT, RECT, SIZE
from functools import partial
from typing import Any
from unittest.mock import Mock

import pytest

from ritmelli.ports.window import chromeless, run
from ritmelli.ports.window.chromeless_test import HANDLE, RESTORED, Windows, stand_in
from ritmelli.ports.window.corners import pixel

VIEW = 12
PAINT_DELETIONS = (32, 33, 52, 51)


def calls(f: Mock) -> list[tuple[Any, ...]]:
    def value(arg: Any) -> Any:
        obj = getattr(arg, "_obj", None)
        if isinstance(obj, RECT):
            return obj.left, obj.top, obj.right, obj.bottom
        if isinstance(obj, SIZE):
            return obj.cx, obj.cy
        if isinstance(obj, POINT):
            return obj.x, obj.y
        return (obj.value,) if obj is not None else getattr(arg, "value", arg)

    return [tuple(map(value, c.args)) for c in f.call_args_list]


def desktop(mp: pytest.MonkeyPatch, dpi: int) -> tuple[Mock, Mock, Mock, Windows]:
    windows = stand_in(mp, RESTORED, zoomed=False, autohide=None)
    u, g, dwm = Mock(page=(108, 50, 892, 642)), Mock(), Mock()
    libs = {"comctl32": windows, "shell32": windows, "gdi32": g, "dwmapi": dwm}
    users = iter([windows, u])

    def load(name: str) -> object:
        return next(users) if name == "user32" else libs[name]

    def rect(hwnd: Any, p: Any) -> int:
        box = {HANDLE: windows.window, VIEW: u.page}[hwnd.value]
        ctypes.cast(p, ctypes.POINTER(RECT))[0] = RECT(*box)
        return 1

    mp.setattr(ctypes, "WinDLL", load)
    u.GetWindowRect.side_effect, u.GetDpiForWindow.return_value = rect, dpi
    for f in (u.IsZoomed, u.IsIconic, u.IsWindowVisible, u.GetWindowLongW):
        f.return_value = 0
    dwm.DwmSetWindowAttribute.return_value = 0
    u.CreateWindowExW.side_effect, u.GetDCEx.return_value = range(20, 40), 30
    g.CreateRectRgn.side_effect = range(31, 50)
    g.CreateSolidBrush.side_effect = range(51, 70)
    g.CreateCompatibleDC.side_effect = range(71, 91)
    g.CreateBitmap.side_effect = range(91, 111)
    g.SelectObject.side_effect = [v for i in range(20) for v in (111 + i, 91 + i)]
    g.attach_mock(u.UpdateLayeredWindow, "UpdateLayeredWindow")
    return u, g, dwm, windows


def test_premultiplied_rim_on_both_sides_of_the_cut() -> None:
    bgr = bytes.fromhex(run.BACKGROUND[1:])[::-1]
    white_over_graphite = bytes(round(c * 0.88 + 255 * 0.12) for c in bgr)
    assert pixel(1) == white_over_graphite + b"\xff"
    assert pixel(0.5) == pixel(1.5) == bytes([26, 22, 20, 128])
    assert pixel(-1) == pixel(3) == bytes(4)


def check_uploads(g: Mock, count: int) -> None:
    steps: list[tuple[str, int] | tuple[str, int, int]] = []
    for name, args, _ in g.method_calls:
        if name == "SelectObject":
            steps.append((name, args[0].value, args[1].value))
        elif name == "UpdateLayeredWindow":
            steps.append((name, args[4].value, args[0].value))
        elif name in ("DeleteObject", "DeleteDC"):
            steps.append((name, args[0].value))
    assert steps == [("DeleteObject", obj) for obj in PAINT_DELETIONS] + [
        step
        for i in range(count)
        for step in (
            ("SelectObject", 71 + i, 91 + i),
            ("UpdateLayeredWindow", 71 + i, 21 + i),
            ("SelectObject", 71 + i, 111 + i),
            ("DeleteObject", 91 + i),
            ("DeleteDC", 71 + i),
        )
    ]


def check_tiles(u: Mock, g: Mock, r: int) -> None:
    for f in (g.CreateCompatibleDC, g.CreateBitmap, g.SelectObject):
        assert f.restype is ctypes.c_void_p
    assert calls(g.CreateCompatibleDC) == [(None,)] * 4
    check_uploads(g, 4)
    source_over = int.from_bytes([0, 0, 255, 1], "little")
    assert calls(u.UpdateLayeredWindow) == [
        (21 + i, None, None, (r, r), 71 + i, (0, 0), 0, (source_over,), 2)
        for i in range(4)
    ]
    bitmaps = calls(g.CreateBitmap)
    assert len(bitmaps) == 4
    if r == 16:
        y, expected = 5, bytes(3) + bytes([45, 237, 89]) + bytes(10)
        tip = bytes([204, 237, 253])
    else:
        y, expected = 7, bytes(6) + bytes([114, 213, 35]) + bytes(15)
        tip = bytes([221, 243, 254])
    for i, (w, h, planes, bits, data) in enumerate(bitmaps):
        assert (w, h, planes, bits, len(data)) == (r, r, 1, 32, 4 * r * r)
        alpha = data[3::4]
        rows = [alpha[start : start + r] for start in range(0, len(alpha), r)]
        if i >= 2:
            rows.reverse()
        if i % 2:
            rows = [row[::-1] for row in rows]
        assert rows[y] == expected
        assert rows[0][0] == rows[-1][-1] == 0
        assert rows[0][-3:] == bytes(row[0] for row in rows[-3:]) == tip


def check_position(u: Mock, grip: int, r: int) -> None:
    left, top, right, bottom = u.page
    positions = [(right + 1, top)]
    positions.extend((x, y) for y in (top, bottom - r) for x in (left, right - r))
    assert calls(u.SetWindowPos)[-5:] == [
        (hw, None, x, y, 0, 0, 0x55) for hw, (x, y) in enumerate(positions, grip)
    ]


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
    assert calls(dwm.DwmSetWindowAttribute) == [(HANDLE, 34, (0xFFFFFFFE,), 4)]
    assert calls(u.SetWindowLongW) == [(HANDLE, -20, 0x80000)]
    (background,), (key,) = calls(g.CreateSolidBrush)
    rgb = bytes.fromhex(run.BACKGROUND[1:])
    assert key != background == int.from_bytes(rgb, "little")
    assert calls(u.SetLayeredWindowAttributes) == [(HANDLE, key, 255, 1), (20, 0, 1, 2)]
    for f in (u.GetDCEx, u.CreateWindowExW, g.CreateSolidBrush, g.CreateRectRgn):
        assert f.restype is ctypes.c_void_p
    assert calls(u.GetWindowRgn) == [(VIEW, 33)]
    for f in (u.IsZoomed, u.IsIconic, u.IsWindowVisible, u.GetDpiForWindow):
        assert set(calls(f)) == {(HANDLE,)}
    assert calls(u.CreateWindowExW) == [
        (style, "STATIC", None, 0x80000000, 0, 0, w, r, HANDLE, None, None, None)
        for style, w in [(0x8080080, 7)] + [(0x80800A0, r)] * 4
    ]
    check_position(u, 20, r)
    check_tiles(u, g, r)
    assert calls(g.CreateRectRgn) == [(0, 0, 784, 592), (0, 0, 0, 0), (0, 0, 0, 0)]
    strips = calls(g.SetRectRgn)
    if r == 16:
        cuts = [16, 11, 8, 7, 6, 5, 4, 3, 2, 2, 2] + [1] * 5
    else:
        cuts = [24, 17, 15, 13, 11, 10, 8, 7, 6, 6, 5, 4, 4, 3, 3, 2, 2] + [1] * 7
    assert strips == [
        (32, left, top, left + cut, top + 1)
        for y, cut in enumerate(cuts)
        for top in (y, 591 - y)
        for left in (0, 784 - cut)
    ]
    assert calls(g.CombineRgn) == [(31, 31, 32, 4)] * len(strips)
    assert calls(u.SetWindowRgn) == [(VIEW, 31, True)]
    assert calls(u.GetDCEx) == [(HANDLE, None, 3)]
    assert calls(g.OffsetRgn) == [(33, 8, 0)]
    assert calls(g.ExtSelectClipRgn) == [(30, 33, 4)]
    assert calls(u.FillRect) == [
        (30, (0, 0, 800, 600), 51),
        (30, (7, 0, 793, 593), 52),
    ]


def check_maximized(u: Mock, g: Mock) -> None:
    assert u.GetWindowRgn.call_count == 2
    assert len(brushes := calls(g.CreateSolidBrush)) == 5 and brushes[4] == brushes[0]
    assert calls(u.FillRect)[4:] == [(30, (0, 0, 800, 600), 55)]
    assert calls(g.DeleteObject)[-1] == (55,)
    assert calls(u.ReleaseDC) == [(HANDLE, 30)] * 3
    assert calls(u.SetWindowRgn)[1:] == [(VIEW, None, True)] * 2
    assert calls(u.InvalidateRect) == [(HANDLE, None, True)]
    assert sorted(calls(u.DestroyWindow)) == [(i,) for i in range(20, 25)]


@pytest.mark.parametrize("dpi,r", [(96, 16), (144, 24)])
def test_window_corners(monkeypatch: pytest.MonkeyPatch, dpi: int, r: int) -> None:
    u, g, dwm, windows = desktop(monkeypatch, dpi)
    undo = chromeless.take_off_title_bar(HANDLE, VIEW)
    proc = chromeless.subclasses[HANDLE]

    def send(msg: int = 0x47, *_: Any) -> int:
        return proc(HANDLE, msg, 0, 0, 1, 0)

    assert send(15) == 30 and send() == 142
    assert not u.GetDCEx.called and not u.CreateWindowExW.called
    u.IsWindowVisible.return_value = u.SetWindowRgn.return_value = 1
    u.SetWindowPos.side_effect = partial(send, 15)
    assert send() == 142
    check_cut(u, g, dwm, r, windows)
    windows.window, u.page = (100, 60, 900, 660), (108, 60, 892, 652)
    assert send() == 142 and g.CreateBitmap.call_count == 4
    check_position(u, 20, r)
    assert send(0x84) == 264 and u.SetWindowRgn.call_count == u.GetDCEx.call_count == 1
    assert send(15) == 30 and u.GetDCEx.call_count == 2
    u.IsZoomed.return_value, u.SetWindowRgn.side_effect = 1, [0, 1]
    assert send() == 142
    check_maximized(u, g)
    u.IsZoomed.return_value, u.SetWindowRgn.side_effect = 0, None
    right, bottom = (842, 172) if dpi == 96 else (892, 122)
    windows.window, u.page = (100, 60, right + 8, bottom + 8), (108, 60, right, bottom)
    assert send() == 142 and calls(u.SetWindowRgn)[-1] == (VIEW, 35, True)
    check_position(u, 25, r)
    windows.window, u.page = (100, 60, 900, 180), (108, 60, 892, 172)
    assert send() == 142 and calls(g.CreateRectRgn)[-3] == (0, 0, 784, 112)
    assert calls(u.SetWindowRgn)[-1] == (VIEW, 38, True)
    check_position(u, 25, r)
    windows.window = (106, 60, 894, 174)
    assert send() == 142 and calls(u.CreateWindowExW)[-5][6:8] == (1, r)
    u.GetDpiForWindow.return_value = 336
    assert send() == 142 and calls(u.CreateWindowExW)[-5][6:8] == (1, 56)
    check_position(u, 35, 56)
    u.GetWindowLongW.return_value = 0x80002
    undo()
    assert send() == 142 and calls(u.GetWindowLongW) == [(HANDLE, -20)] * 2
    assert calls(u.SetWindowLongW)[-1] == (HANDLE, -20, 2)
    assert sorted(calls(u.DestroyWindow)) == [(i,) for i in range(20, 40)]
    assert calls(u.SetWindowRgn)[-1] == (VIEW, None, True)
    assert calls(dwm.DwmSetWindowAttribute)[-1] == (HANDLE, 34, (0xFFFFFFFF,), 4)


@pytest.mark.parametrize("case", ["style", "margin", "height"])
def test_unsuitable_window(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    check_refusal(monkeypatch, case)


def check_refusal(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    u, g, dwm, windows = desktop(monkeypatch, 96)
    u.IsWindowVisible.return_value = 1
    right = 899 if case == "margin" else 892
    u.page = (108, 50, right, 81 if case == "height" else 642)
    u.GetWindowLongW.return_value = 0x80000 if case == "style" else 0
    u.SetLayeredWindowAttributes.side_effect = [case != "key", case != "alpha"]
    u.SetWindowRgn.return_value = case != "region"
    u.SetWindowPos.return_value = case != "move"
    undo = chromeless.take_off_title_bar(HANDLE, VIEW)
    windows.subclassed = case != "grip"
    proc = chromeless.subclasses[HANDLE]
    proc(HANDLE, 0x47, 0, 0, 1, 0)
    assert u.CreateWindowExW.called == (case in ("alpha", "grip", "region", "move"))
    assert calls(u.DestroyWindow) == ([(20,)] if u.CreateWindowExW.called else [])
    clips = [(VIEW, 31, True)] if case in ("region", "move") else []
    removed = [(VIEW, None, True)] if case == "move" else []
    assert calls(u.SetWindowRgn) == clips + removed
    if case != "move":
        assert calls(g.DeleteObject) == ([(31,), (32,)] if case == "region" else [])
    if case != "style":
        assert calls(dwm.DwmSetWindowAttribute)[-1] == (HANDLE, 34, (0xFFFFFFFF,), 4)
    proc(HANDLE, 0x82, 0, 0, 1, 0)
    undo()
    assert len(calls(dwm.DwmSetWindowAttribute)) == (0 if case == "style" else 2)
