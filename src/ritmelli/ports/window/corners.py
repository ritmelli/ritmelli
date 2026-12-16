"""Clip only WebView2 to keep the resize borders and the Windows shadow."""

import ctypes
from collections.abc import Callable
from ctypes import byref, c_uint
from ctypes.wintypes import HANDLE, HWND, LPARAM, POINT, RECT, SIZE
from math import ceil, hypot, sqrt

type Proc = Callable[..., int]

SIDES = ((False, False), (True, False), (False, True), (True, True))
KEY = 0x02FF01
GRAPHITE = 0x1A0F0A
BORDER_COLOR = 34
EXSTYLE = -20
LAYERED = 0x80000
NOACTIVATE_TOOL = 0x08000080
TRANSPARENT = 0x20
SOURCE_ALPHA = 0x01FF0000
POPUP = 0x80000000
MOVE_ONLY = 0x55
WM_WINDOWPOSCHANGED = 0x47
WM_NCHITTEST = 0x84
WM_NCLBUTTONDOWN = 0xA1
HTTOPRIGHT = 14
WM_PAINT = 0x0F
RGN_DIFF = 4


def depth(radius: int, x: int, y: int) -> float:
    """Distance into the arc, with full pixel coverage starting at one."""
    return radius + 0.5 - hypot(radius - x - 0.5, radius - y - 0.5)


def pixel(distance: float) -> bytes:
    """White at 12% over graphite, in premultiplied BGRA."""
    alpha = max(0.0, min(distance, 2 - distance))
    return bytes(round(alpha * value) for value in (53, 44, 39, 255))


def _check(handle: int) -> int:
    if not handle:
        raise OSError
    return handle


class Corners:
    """The key can swallow a drag in the top right resize margin. Give that margin
    its own grip at the lowest nonzero alpha, outside the visible window."""

    def __init__(self, window: int, child: int, hook: Callable[[HWND], int]) -> None:
        self.owner, self.child, self.hook = HWND(window), HWND(child), hook
        self.user = ctypes.WinDLL("user32")
        self.gdi = ctypes.WinDLL("gdi32")
        self.border = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
        self.user.GetDCEx.restype = HANDLE
        self.user.CreateWindowExW.restype = HWND
        self.gdi.CreateSolidBrush.restype = HANDLE
        self.gdi.CreateRectRgn.restype = HANDLE
        self.gdi.CreateCompatibleDC.restype = HANDLE
        self.gdi.CreateBitmap.restype = HANDLE
        self.gdi.SelectObject.restype = HANDLE
        self.tiles: list[HWND] = []
        self.grip = HWND()
        self.shape: tuple[int, int, int, int] | None = None
        self.enabled = False
        self.busy = False

    def _enable(self) -> None:
        styles = self.user.GetWindowLongW(self.owner, EXSTYLE)
        if styles & LAYERED or self.border(
            self.owner, BORDER_COLOR, byref(c_uint(0xFFFFFFFE)), 4
        ):
            raise OSError
        self.enabled = True
        self.user.SetWindowLongW(self.owner, EXSTYLE, styles | LAYERED)
        _check(self.user.SetLayeredWindowAttributes(self.owner, KEY, 255, 1))

    def stop(self) -> None:
        self.busy = True
        self._clear()
        if self.enabled:
            styles = self.user.GetWindowLongW(self.owner, EXSTYLE)
            self.user.SetWindowLongW(self.owner, EXSTYLE, styles & ~LAYERED)
            self.border(self.owner, BORDER_COLOR, byref(c_uint(0xFFFFFFFF)), 4)

    def _clear(self) -> None:
        for tile in self.tiles:
            self.user.DestroyWindow(tile)
        self.tiles.clear()
        if self.grip:
            self.user.DestroyWindow(self.grip)
            self.grip = HWND()
        remove = self.user.SetWindowRgn
        if self.shape and (
            remove(self.child, None, True) or remove(self.child, None, True)
        ):
            self.shape = None
            self.user.InvalidateRect(self.owner, None, True)

    def _popup(self, width: int, height: int, style: int) -> HWND:
        flags = NOACTIVATE_TOOL | LAYERED | style
        window = self.user.CreateWindowExW(
            flags,
            "STATIC",
            None,
            POPUP,
            0,
            0,
            width,
            height,
            self.owner,
            None,
            None,
            None,
        )
        return HWND(_check(window))

    def _tile(self, r: int, right: bool, bottom: bool) -> None:
        tile = self._popup(r, r, TRANSPARENT)
        self.tiles.append(tile)
        rows = reversed(range(r)) if bottom else range(r)
        pixels = b"".join(
            pixel(depth(r, r - x - 1 if right else x, y))
            for y in rows
            for x in range(r)
        )
        g = self.gdi
        dc = HANDLE(_check(g.CreateCompatibleDC(None)))
        try:
            bmp = HANDLE(_check(g.CreateBitmap(r, r, 1, 32, pixels)))
            try:
                old = HANDLE(_check(g.SelectObject(dc, bmp)))
                try:
                    blend = byref(c_uint(SOURCE_ALPHA))
                    update = self.user.UpdateLayeredWindow
                    size, origin = byref(SIZE(r, r)), byref(POINT())
                    _check(update(tile, None, None, size, dc, origin, 0, blend, 2))
                finally:
                    g.SelectObject(dc, old)
            finally:
                g.DeleteObject(bmp)
        finally:
            g.DeleteDC(dc)

    def _paint(self) -> None:
        """Reset the old holes before painting outside the new region."""
        u, g = self.user, self.gdi
        dc = HANDLE(_check(u.GetDCEx(self.owner, None, 3)))
        graphite = HANDLE(g.CreateSolidBrush(GRAPHITE))
        try:
            bounds = RECT()
            _check(u.GetWindowRect(self.owner, byref(bounds)))
            box = RECT(0, 0, bounds.right - bounds.left, bounds.bottom - bounds.top)
            _check(u.FillRect(dc, byref(box), graphite))
            if not self.shape:
                return
            area = HANDLE(g.CreateRectRgn(0, 0, 0, 0))
            brush = HANDLE(g.CreateSolidBrush(KEY))
            try:
                _check(u.GetWindowRgn(self.child, area))
                x = self.shape[-1]
                _check(g.OffsetRgn(area, x, 0))
                box = RECT(x - 1, 0, box.right - x + 1, box.bottom - x + 1)
                _check(g.ExtSelectClipRgn(dc, area, RGN_DIFF))
                _check(u.FillRect(dc, byref(box), brush))
            finally:
                g.DeleteObject(area)
                g.DeleteObject(brush)
        finally:
            g.DeleteObject(graphite)
            u.ReleaseDC(self.owner, dc)

    def _cut(self, width: int, height: int, r: int, margin: int) -> None:
        """Leave the rim any pixel whose center is less than half a pixel inside."""
        g = self.gdi
        inside = r - 0.5
        area = HANDLE(_check(g.CreateRectRgn(0, 0, width, height)))
        strip = HANDLE(g.CreateRectRgn(0, 0, 0, 0))
        try:
            for y in range(r):
                cut = ceil(inside - sqrt(inside * inside - (inside - y) ** 2))
                if cut <= 1:
                    break
                for right, bottom in SIDES:
                    left = width + 1 - cut if right else -1
                    top = height - y if bottom else y
                    _check(g.SetRectRgn(strip, left, top, left + cut, top + 1))
                    _check(g.CombineRgn(area, area, strip, RGN_DIFF))
            _check(self.user.SetWindowRgn(self.child, area, True))
        except OSError:
            g.DeleteObject(area)
            raise
        finally:
            g.DeleteObject(strip)
        self.shape = width, height, r, margin
        self._paint()

    def _place(self) -> None:
        u, h = self.user, self.owner
        if u.IsZoomed(h) or u.IsIconic(h) or not u.IsWindowVisible(h):
            if self.shape:
                self._clear()
                self._paint()
            return
        if not self.enabled:
            self._enable()
        box, page = RECT(), RECT()
        _check(u.GetWindowRect(self.owner, byref(box)))
        _check(u.GetWindowRect(self.child, byref(page)))
        width, height = page.right - page.left, page.bottom - page.top
        r = round(16 * _check(u.GetDpiForWindow(h)) / 96)
        margin = box.right - page.right
        if min(width, height) < 2 * r or margin <= 1:
            raise OSError
        if self.shape and self.shape[2:] != (r, margin):
            self._clear()
        if not self.grip:
            self.grip = self._popup(margin - 1, r, 0)
            _check(u.SetLayeredWindowAttributes(self.grip, 0, 1, 2))
            _check(self.hook(self.grip))
        if self.shape != (width, height, r, margin):
            self._cut(width, height, r, margin)
        self._move(page, r)

    def _move(self, page: RECT, r: int) -> None:
        move = self.user.SetWindowPos
        _check(move(self.grip, None, page.right + 1, page.top, 0, 0, MOVE_ONLY))
        if not self.tiles:
            for right, bottom in SIDES:
                self._tile(r, right, bottom)
        for tile, (right, bottom) in zip(self.tiles, SIDES, strict=True):
            x = page.right + 1 - r if right else page.left - 1
            y = page.bottom + 1 - r if bottom else page.top
            _check(move(tile, None, x, y, 0, 0, MOVE_ONLY))

    def wrap(self, answer: Proc, default: Proc) -> Proc:
        def respond(window: int, message: int, w: int, lp: int, *extra: int) -> int:
            if window == self.owner.value:
                result = answer(window, message, w, lp, *extra)
                self.update(message)
                return result
            if message == WM_NCHITTEST:
                return HTTOPRIGHT
            if message == WM_NCLBUTTONDOWN:
                return self.user.SendMessageW(self.owner, message, w, LPARAM(lp))
            return default(window, message, w, lp)

        return respond

    def update(self, message: int) -> None:
        if self.busy:
            return
        self.busy = True
        try:
            if message == WM_WINDOWPOSCHANGED:
                self._place()
            elif message == WM_PAINT and self.enabled:
                self._paint()
        except OSError:
            self.stop()
        else:
            self.busy = False
