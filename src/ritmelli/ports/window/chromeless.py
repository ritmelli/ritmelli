"""The window with no title bar of Windows, by a subclass that answers WM_NCCALCSIZE.

frameless=True of pywebview sets the border style of the form to None. A window with no
border has no resize border: Windows neither resizes it by its edges nor snaps it to the
edges of the screen. The subclass keeps the style of the window, and with it the
borders and the snap: Windows works out the page as it would, and the page's top goes
back to the top of the window.
"""

import ctypes
from collections.abc import Callable, Sequence
from ctypes.wintypes import BOOL, DWORD, HMONITOR, HWND, LPARAM, RECT, UINT, WPARAM

from ritmelli.ports.window.corners import WM_WINDOWPOSCHANGED, Corners, Proc
from ritmelli.ports.window.tuning import AUTOHIDE_GAP

SUBCLASS = 1
WM_NCDESTROY = 0x82
WM_NCCALCSIZE = 0x83
WM_WINDOWPOSCHANGING = 0x46
SWP_NOSIZE = 0x01
SWP_FRAMECHANGED_IN_PLACE = 0x37
SM_CYFRAME = 33
SM_CXPADDEDBORDER = 92
MONITOR_DEFAULTTONEAREST = 2
ABM_GETAUTOHIDEBAREX = 11
EDGES = 4

subclasses: dict[int, Callable[..., int]] = {}
retired: list[Callable[..., int]] = []


class WindowPos(ctypes.Structure):
    """WINDOWPOS."""

    _fields_ = [
        ("hwnd", HWND),
        ("hwndInsertAfter", HWND),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("cx", ctypes.c_int),
        ("cy", ctypes.c_int),
        ("flags", UINT),
    ]


class ScreenInfo(ctypes.Structure):
    """MONITORINFO."""

    _fields_ = [
        ("cbSize", DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", DWORD),
    ]


class AppBarData(ctypes.Structure):
    """APPBARDATA."""

    _fields_ = [
        ("cbSize", DWORD),
        ("hWnd", HWND),
        ("uCallbackMessage", UINT),
        ("uEdge", UINT),
        ("rc", RECT),
        ("lParam", LPARAM),
    ]


def page(given: RECT, top: int, gaps: Sequence[int], /) -> tuple[int, int, int, int]:
    """The page from the RECT Windows gave: its top moved to top, and each side moved in
    by its gap, the gaps in the order of a RECT."""
    left, above, right, below = gaps
    return given.left + left, top + above, given.right - right, given.bottom - below


def _maximized(
    user32: ctypes.CDLL, shell32: ctypes.CDLL, window: int, /
) -> tuple[int, list[int]]:
    """The border Windows puts past the screen at the DPI of the window, and the gap
    on each edge of the screen, in the order of a RECT, which the ABE_ edges count in:
    AUTOHIDE_GAP where a taskbar hides itself, 0 elsewhere."""
    dpi_of = ctypes.WINFUNCTYPE(UINT, HWND)(("GetDpiForWindow", user32))
    metric = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_int, UINT)(
        ("GetSystemMetricsForDpi", user32)
    )
    nearest = ctypes.WINFUNCTYPE(HMONITOR, HWND, DWORD)(("MonitorFromWindow", user32))
    read = ctypes.WINFUNCTYPE(BOOL, HMONITOR, ctypes.POINTER(ScreenInfo))(
        ("GetMonitorInfoW", user32)
    )
    ask = ctypes.WINFUNCTYPE(ctypes.c_size_t, DWORD, ctypes.POINTER(AppBarData))(
        ("SHAppBarMessage", shell32)
    )
    screen = ScreenInfo(ctypes.sizeof(ScreenInfo))
    read(nearest(window, MONITOR_DEFAULTTONEAREST), screen)
    bars = (
        AppBarData(ctypes.sizeof(AppBarData), uEdge=edge, rc=screen.rcMonitor)
        for edge in range(EDGES)
    )
    gaps = [int(AUTOHIDE_GAP) if ask(ABM_GETAUTOHIDEBAREX, bar) else 0 for bar in bars]
    dpi = dpi_of(window)
    return metric(SM_CYFRAME, dpi) + metric(SM_CXPADDEDBORDER, dpi), gaps


def _keep_restore_size(default: Proc, zoomed: Proc, iconic: Proc) -> Proc:
    normal, restoring = True, False

    def forward(window: int, message: int, wparam: int, lparam: int) -> int:
        """On restore WinForms can request a second size including the missing title
        bar while handling the size Windows just restored. Keep the latter."""
        nonlocal normal, restoring
        if message == WM_WINDOWPOSCHANGED:
            was_normal = normal
            normal = not (zoomed(window) or iconic(window))
            if normal and not was_normal:
                restoring = True
                try:
                    return default(window, message, wparam, lparam)
                finally:
                    restoring = False
        if message == WM_WINDOWPOSCHANGING and restoring:
            WindowPos.from_address(lparam).flags |= SWP_NOSIZE
        return default(window, message, wparam, lparam)

    return forward


def take_off_title_bar(handle: int, view: int = 0, /) -> Callable[[], None]:
    """Takes the title bar off the window of the handle and gives the undo, which puts
    it back. Maximized, the page's top goes down by the border Windows puts past the
    screen. It runs on the thread of the window, as the subclass functions of Windows
    ask. When Windows refuses the subclass, it raises OSError and the title bar stays.

    The function of the subclass stays in subclasses, by the handle, while Windows can
    call it, then in retired until the process ends: it leaves inside a call of its
    own, on the WM_NCDESTROY of the window. The undo finds it by the handle, so it does
    not fail once the window took it off.
    """
    user32 = ctypes.WinDLL("user32")
    comctl32 = ctypes.WinDLL("comctl32")
    shell32 = ctypes.WinDLL("shell32")
    procedure = ctypes.WINFUNCTYPE(
        LPARAM, HWND, UINT, WPARAM, LPARAM, ctypes.c_size_t, ctypes.c_size_t
    )
    install = ctypes.WINFUNCTYPE(
        BOOL, HWND, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t
    )(("SetWindowSubclass", comctl32))
    remove = ctypes.WINFUNCTYPE(BOOL, HWND, ctypes.c_void_p, ctypes.c_size_t)(
        ("RemoveWindowSubclass", comctl32)
    )
    default = ctypes.WINFUNCTYPE(LPARAM, HWND, UINT, WPARAM, LPARAM)(
        ("DefSubclassProc", comctl32)
    )
    place = ctypes.WINFUNCTYPE(
        BOOL, HWND, HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, UINT
    )(("SetWindowPos", user32))
    zoomed = ctypes.WINFUNCTYPE(BOOL, HWND)(("IsZoomed", user32))
    iconic = ctypes.WINFUNCTYPE(BOOL, HWND)(("IsIconic", user32))

    def retire(window: int, /) -> None:
        if (subclass := subclasses.pop(window, None)) is not None:
            remove(window, subclass, SUBCLASS)
            retired.append(subclass)

    forward = _keep_restore_size(default, zoomed, iconic)

    def answer(
        window: int, message: int, wparam: int, lparam: int, _id: int, _data: int
    ) -> int:
        if message == WM_NCDESTROY:
            retire(window)
        if message != WM_NCCALCSIZE:
            return forward(window, message, wparam, lparam)
        given = RECT.from_address(lparam)
        top = given.top
        answered = default(window, message, wparam, lparam)
        border, gaps = (
            _maximized(user32, shell32, window) if zoomed(window) else (0, [0, 0, 0, 0])
        )
        given.left, given.top, given.right, given.bottom = page(
            given, top + border, gaps
        )
        return answered

    def redraw() -> None:
        place(handle, None, 0, 0, 0, 0, SWP_FRAMECHANGED_IN_PLACE)

    def undo() -> None:
        if corners and handle in subclasses:
            corners.stop()
        retire(handle)
        redraw()

    corners = (
        Corners(handle, view, lambda grip: install(grip, subclass, SUBCLASS, 0))
        if view
        else None
    )
    subclass = procedure(corners.wrap(answer, default) if corners else answer)
    if not install(handle, subclass, SUBCLASS, 0):
        raise OSError(f"Windows did not subclass the window {handle:#x}")
    subclasses[handle] = subclass
    redraw()
    return undo
