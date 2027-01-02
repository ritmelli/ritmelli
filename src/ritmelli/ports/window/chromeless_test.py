import ctypes
import gc
import sys
from collections.abc import Callable
from ctypes import wintypes
from typing import Any

import pytest

from ritmelli.ports.window import chromeless

HANDLE = 0x10E2A
SCREEN_HANDLE = 0x5E1
WM_NCDESTROY = 0x82
WM_NCCALCSIZE = 0x83
SIDE = 12
CAPTION = 45
RESTORED = (100, 50, 900, 650)
MAXIMIZED = (-12, -12, 1452, 912)
SCREEN = (0, 0, 1440, 900)
REDRAW = ("SetWindowPos", HANDLE, None, 0, 0, 0, 0, 0x37)
HIDDEN = (0, "STATIC", None, 0xCF0000, 200, 150, 640, 480, None, None, None, None)
HIDDEN_MAXIMIZED = (*HIDDEN[:3], 0x1CF0000, *HIDDEN[4:])
SPI_GETWORKAREA = 0x30
Rect = tuple[int, int, int, int]


class Windows:
    """user32, comctl32 and shell32 for one window, as the subclass calls them."""

    def __init__(self, window: Rect, zoomed: bool, autohide: int | None) -> None:
        self.window = window
        self.zoomed = zoomed
        self.minimized = False
        self.autohide = autohide
        self.subclassed = True
        self.procedure: Callable[..., int] | None = None
        self.subclass: int | None = None
        self.called: list[tuple[object, ...]] = []
        self.answers: list[int] = []
        self.pages: list[Rect] = []

    def SetWindowSubclass(
        self, window: int, procedure: Callable[..., int], subclass: int, data: int
    ) -> bool:
        self.called.append(("SetWindowSubclass", window, data))
        self.procedure, self.subclass = procedure, subclass
        return self.subclassed

    def RemoveWindowSubclass(
        self, window: int, procedure: object, subclass: int
    ) -> int:
        mine = procedure is self.procedure and subclass == self.subclass
        self.called.append(("RemoveWindowSubclass", window, mine))
        self.procedure = None
        return 1

    def DefSubclassProc(
        self, window: int, message: int, wparam: int, lparam: int
    ) -> int:
        if message == WM_NCCALCSIZE:
            given = wintypes.RECT.from_address(lparam)
            given.left, given.top = given.left + SIDE, given.top + CAPTION
            given.right, given.bottom = given.right - SIDE, given.bottom - SIDE
        return message * 2

    def SetWindowPos(
        self, window: int, after: None, x: int, y: int, cx: int, cy: int, flags: int
    ) -> int:
        self.called.append(("SetWindowPos", window, after, x, y, cx, cy, flags))
        given = wintypes.RECT(*self.window)
        sent = (window, WM_NCCALCSIZE, 1, ctypes.addressof(given))
        if self.procedure is None:
            self.answers.append(self.DefSubclassProc(*sent))
        else:
            self.answers.append(self.procedure(*sent, 1, 0))
        self.pages.append((given.left, given.top, given.right, given.bottom))
        return 1

    def IsZoomed(self, window: int) -> bool:
        return {HANDLE: self.zoomed}[window]

    def IsIconic(self, window: int) -> bool:
        return {HANDLE: self.minimized}[window]

    def GetDpiForWindow(self, window: int) -> int:
        return {HANDLE: 144}[window]

    def GetSystemMetricsForDpi(self, index: int, dpi: int) -> int:
        return {(33, 144): 8, (92, 144): 4}[index, dpi]

    def MonitorFromWindow(self, window: int, flags: int) -> int:
        return {(HANDLE, 2): SCREEN_HANDLE}[window, flags]

    def GetMonitorInfoW(self, screen: int, info: Any) -> int:
        assert (screen, info.cbSize) == (SCREEN_HANDLE, ctypes.sizeof(info))
        info.rcMonitor = wintypes.RECT(*SCREEN)
        return 1

    def SHAppBarMessage(self, message: int, data: Any) -> int:
        bar = data.rc
        asked = (message, data.cbSize, (bar.left, bar.top, bar.right, bar.bottom))
        assert asked == (11, ctypes.sizeof(data), SCREEN)
        return 0x2B if data.uEdge == self.autohide else 0


def prototype(restype: Any, *argtypes: Any) -> Callable[..., Callable[..., object]]:
    ctypes.CFUNCTYPE(restype, *argtypes)

    def made(target: tuple[str, Windows] | Callable[..., int]) -> Callable[..., object]:
        function = target if callable(target) else getattr(target[1], target[0])

        def called(*args: object) -> object:
            assert len(args) == len(argtypes)
            return function(*args)

        return called

    return made


def stand_in(
    monkeypatch: pytest.MonkeyPatch, window: Rect, *, zoomed: bool, autohide: int | None
) -> Windows:
    windows = Windows(window, zoomed, autohide)
    dlls = dict.fromkeys(("user32", "comctl32", "shell32"), windows)
    monkeypatch.setattr(ctypes, "WinDLL", dlls.__getitem__, raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", prototype, raising=False)
    monkeypatch.setattr(chromeless, "subclasses", {})
    monkeypatch.setattr(chromeless, "retired", [])
    return windows


def test_a_restored_window_keeps_its_borders_and_gets_its_title_bar_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = stand_in(monkeypatch, RESTORED, zoomed=False, autohide=None)
    undo = chromeless.take_off_title_bar(HANDLE, 0)
    procedure = chromeless.subclasses[HANDLE]
    undo()
    assert windows.pages == [(112, 50, 888, 638), (112, 95, 888, 638)]
    assert windows.answers[0] == 0x106
    assert windows.called == [
        ("SetWindowSubclass", HANDLE, 0),
        REDRAW,
        ("RemoveWindowSubclass", HANDLE, True),
        REDRAW,
    ]
    assert chromeless.subclasses == {} and chromeless.retired == [procedure]


@pytest.mark.parametrize(
    ("edge", "shown"), [(3, (0, 0, 1440, 898)), (0, (2, 0, 1440, 900))]
)
def test_a_maximized_window_fills_the_screen_and_leaves_room_for_a_taskbar_that_hides(
    monkeypatch: pytest.MonkeyPatch, edge: int, shown: Rect
) -> None:
    windows = stand_in(monkeypatch, MAXIMIZED, zoomed=True, autohide=edge)
    chromeless.take_off_title_bar(HANDLE, 0)
    assert windows.pages == [shown]


def test_a_window_that_ends_retires_its_subclass_and_the_undo_after_it_removes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = stand_in(monkeypatch, RESTORED, zoomed=False, autohide=None)
    undo = chromeless.take_off_title_bar(HANDLE, 0)
    procedure = chromeless.subclasses[HANDLE]
    ended = procedure(HANDLE, WM_NCDESTROY, 0, 0, 1, 0)
    assert chromeless.subclasses == {} and chromeless.retired == [procedure]
    undo()
    assert ended == 0x104
    assert windows.called[2:] == [("RemoveWindowSubclass", HANDLE, True), REDRAW]


def test_a_window_windows_refuses_to_subclass_keeps_its_title_bar_and_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows = stand_in(monkeypatch, RESTORED, zoomed=False, autohide=None)
    windows.subclassed = False
    with pytest.raises(OSError, match="did not subclass the window 0x10e2a"):
        chromeless.take_off_title_bar(HANDLE, 0)
    assert windows.called == [("SetWindowSubclass", HANDLE, 0)]
    assert chromeless.subclasses == {}


def placed(user32: ctypes.CDLL, handle: int) -> tuple[int, Rect]:
    """The top of the window and its page, on the screen."""
    window, given = wintypes.RECT(), wintypes.RECT()
    user32.GetWindowRect(ctypes.c_void_p(handle), ctypes.byref(window))
    user32.GetClientRect(ctypes.c_void_p(handle), ctypes.byref(given))
    user32.MapWindowPoints(ctypes.c_void_p(handle), None, ctypes.byref(given), 2)
    return window.top, (given.left, given.top, given.right, given.bottom)


@pytest.mark.skipif(sys.platform != "win32", reason="a window of Windows")
def test_a_real_window_has_no_title_bar_until_the_undo_and_its_end_retires_its_subclass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A window of a step that fails stays, hidden, until the process ends: destroying
    it would send messages to a subclass the module may have lost. The second window
    opens maximized, so the subclass asks Windows for its screen and its taskbars, in
    MONITORINFO and APPBARDATA of the sizes and uEdge offset documented for 64 bits."""
    monkeypatch.setattr(chromeless, "subclasses", {})
    monkeypatch.setattr(chromeless, "retired", [])
    monkeypatch.setattr(chromeless, "AUTOHIDE_GAP", 0)
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = wintypes.HWND
    first = user32.CreateWindowExW(*HIDDEN)
    top, bordered = placed(user32, first)
    undo = chromeless.take_off_title_bar(first, 0)
    gc.collect()
    kept = chromeless.subclasses.get(first)
    assert kept is not None
    user32.SetWindowPos(ctypes.c_void_p(first), None, 0, 0, 0, 0, 0x37)
    assert placed(user32, first) == (top, (bordered[0], top, *bordered[2:]))
    undo()
    assert placed(user32, first) == (top, bordered)
    user32.DestroyWindow(ctypes.c_void_p(first))
    second = user32.CreateWindowExW(*HIDDEN_MAXIMIZED)
    chromeless.take_off_title_bar(second, 0)
    work = wintypes.RECT()
    user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(work), 0)
    assert placed(user32, second)[1] == (work.left, work.top, work.right, work.bottom)
    ended = chromeless.subclasses[second]
    user32.DestroyWindow(ctypes.c_void_p(second))
    assert chromeless.subclasses == {} and chromeless.retired == [kept, ended]
    sizes = ctypes.sizeof(chromeless.ScreenInfo), ctypes.sizeof(chromeless.AppBarData)
    assert sizes == (40, 48) and bytes(chromeless.AppBarData(uEdge=3))[20] == 3
