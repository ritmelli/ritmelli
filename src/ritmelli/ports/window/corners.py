"""Clip only WebView2 to keep the resize borders and the Windows shadow."""

import ctypes
from collections.abc import Callable
from ctypes import byref, c_uint
from ctypes.wintypes import HANDLE, HWND, LPARAM, RECT
from math import sqrt

type Proc = Callable[..., int]

SIDES = ((False, False), (True, False), (False, True), (True, True))
KEY = 0x02FF01
GRAPHITE = 0x1A0F0A
BORDER_COLOR = 34
EXSTYLE = -20
LAYERED = 0x80000
NOACTIVATE_TOOL = 0x08000080
POPUP = 0x80000000
MOVE_ONLY = 0x55
WM_WINDOWPOSCHANGED = 0x47
WM_NCHITTEST = 0x84
WM_NCLBUTTONDOWN = 0xA1
HTTOPRIGHT = 14
WM_PAINT = 0x0F
RGN_DIFF = 4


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
        if self.grip:
            self.user.DestroyWindow(self.grip)
            self.grip = HWND()
        remove = self.user.SetWindowRgn
        if self.shape and (
            remove(self.child, None, True) or remove(self.child, None, True)
        ):
            self.shape = None
            self.user.InvalidateRect(self.owner, None, True)

    def _grip(self, width: int, radius: int) -> HWND:
        flags = NOACTIVATE_TOOL | LAYERED
        size = 0, 0, width, radius
        window = self.user.CreateWindowExW(
            flags, "STATIC", None, POPUP, *size, self.owner, None, None, None
        )
        return HWND(_check(window))

    def _paint(self) -> None:
        """Reset the old holes before painting outside the new region."""
        u, g = self.user, self.gdi
        dc = HANDLE(_check(u.GetDCEx(self.owner, None, 3)))
        area = HANDLE(g.CreateRectRgn(0, 0, 0, 0))
        brush = HANDLE(g.CreateSolidBrush(KEY))
        graphite = HANDLE(g.CreateSolidBrush(GRAPHITE))
        try:
            bounds = RECT()
            _check(u.GetWindowRect(self.owner, byref(bounds)))
            box = RECT(0, 0, bounds.right - bounds.left, bounds.bottom - bounds.top)
            _check(u.FillRect(dc, byref(box), graphite))
            if not self.shape:
                return
            _check(u.GetWindowRgn(self.child, area))
            x = self.shape[-1]
            _check(g.OffsetRgn(area, x, 0))
            box = RECT(x - 1, 0, box.right - x + 1, box.bottom - x + 1)
            _check(g.ExtSelectClipRgn(dc, area, RGN_DIFF))
            _check(u.FillRect(dc, byref(box), brush))
        finally:
            g.DeleteObject(area)
            g.DeleteObject(brush)
            g.DeleteObject(graphite)
            u.ReleaseDC(self.owner, dc)

    def _cut(self, width: int, height: int, r: int, margin: int) -> None:
        g = self.gdi
        area = HANDLE(_check(g.CreateRectRgn(0, 0, width, height)))
        strip = HANDLE(g.CreateRectRgn(0, 0, 0, 0))
        try:
            for y in range(r):
                cut = round(r - sqrt(r * r - (r - y - 0.5) ** 2))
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
            self.grip = self._grip(margin - 1, r)
            _check(u.SetLayeredWindowAttributes(self.grip, 0, 1, 2))
            _check(self.hook(self.grip))
        if self.shape != (width, height, r, margin):
            self._cut(width, height, r, margin)
        move = u.SetWindowPos
        _check(move(self.grip, None, page.right + 1, page.top, 0, 0, MOVE_ONLY))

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
