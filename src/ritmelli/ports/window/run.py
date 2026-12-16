import ctypes
import webbrowser
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from threading import Event, Lock

import webview

from ritmelli.kernel import Emit, runs
from ritmelli.ports.window.chromeless import take_off_title_bar
from ritmelli.ports.window.effects import (
    CloseWindow,
    MaximizeWindow,
    MinimizeWindow,
    RaiseWindow,
    WindowMissing,
    WindowRaised,
    WindowResized,
    WindowShown,
)
from ritmelli.storage.window import opened, saved

CLIENTS = r"SOFTWARE\Microsoft\EdgeUpdate\Clients"
WOW64_CLIENTS = r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients"
WEBVIEW2 = (
    "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
    "{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}",
    "{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}",
    "{65C35B14-6C1D-4122-AC46-7148CC9D6497}",
)
WEBVIEW2_DATA = "janela"
BORDER = 7
VISIBLE = (1320, 790)
SIZE = (VISIBLE[0] + 2 * BORDER, VISIBLE[1] + BORDER)
SMALLEST = (720, 540)
BACKGROUND = "#0a0f1a"
TITLE_BAR_MIDDLE = 20
MONITOR_DEFAULTTONULL = 0
SPI_GETWORKAREA = 0x30
USER_DEFAULT_SCREEN_DPI = 96
WPF_RESTORETOMAXIMIZED = 2

windows: list[webview.Window] = []
close_asked = Event()


class Placement(ctypes.Structure):
    """WINDOWPLACEMENT."""

    _fields_ = [
        ("length", wintypes.UINT),
        ("flags", wintypes.UINT),
        ("showCmd", wintypes.UINT),
        ("ptMinPosition", wintypes.POINT),
        ("ptMaxPosition", wintypes.POINT),
        ("rcNormalPosition", wintypes.RECT),
    ]


def _webview2() -> bool:
    import winreg

    def version(root: int, key: str) -> str:
        try:
            with winreg.OpenKey(root, key) as found:
                return winreg.QueryValueEx(found, "pv")[0]
        except OSError:
            return ""

    places = (
        (winreg.HKEY_LOCAL_MACHINE, WOW64_CLIENTS),
        (winreg.HKEY_LOCAL_MACHINE, CLIENTS),
        (winreg.HKEY_CURRENT_USER, CLIENTS),
    )
    versions = (
        version(root, rf"{key}\{client}") for root, key in places for client in WEBVIEW2
    )
    return any(pv.strip("0.") for pv in versions)


def _on_a_display(x: int, y: int, width: int, /) -> bool:
    middle = wintypes.POINT(x + width // 2, y + TITLE_BAR_MIDDLE)
    user32 = ctypes.WinDLL("user32")
    return bool(user32.MonitorFromPoint(middle, MONITOR_DEFAULTTONULL))


def _placed(folder: Path, /) -> dict[str, int | bool]:
    place = opened(folder)
    match place:
        case {"width": width, "x": x, "y": y} if not _on_a_display(x, y, width):
            return {key: value for key, value in place.items() if key not in ("x", "y")}
        case _:
            return place


def _logical(physical: float, scale: float, /) -> int:
    base = int(physical // scale)
    return min((base, base + 1), key=lambda value: abs(int(value * scale) - physical))


def _first_place() -> dict[str, int | bool]:
    """The first-open window, in logical pixels: VISIBLE centered in the primary work
    area when it fits, with Windows' invisible BORDER on the sides and bottom so
    DWMWA_EXTENDED_FRAME_BOUNDS is VISIBLE; otherwise maximized, restoring to what fits.
    """
    user32 = ctypes.WinDLL("user32")
    user32.SetProcessDPIAware()
    work = wintypes.RECT()
    user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(work), 0)
    scale = user32.GetDpiForSystem() / USER_DEFAULT_SCREEN_DPI
    area_width = round((work.right - work.left) / scale)
    area_height = round((work.bottom - work.top) / scale)
    fits = area_width >= VISIBLE[0] and area_height >= VISIBLE[1]
    width = min(SIZE[0], max(SMALLEST[0], area_width + 2 * BORDER))
    height = min(SIZE[1], max(SMALLEST[1], area_height + BORDER))
    place: dict[str, int | bool] = {
        "width": width,
        "height": height,
        "maximized": not fits,
    }
    if fits:
        place["x"] = _logical((work.left + work.right - int(width * scale)) / 2, scale)
        place["y"] = _logical(
            (work.top + work.bottom - int(VISIBLE[1] * scale)) / 2, scale
        )
    return place


def _normal_place(window: webview.Window, /) -> dict[str, int | bool]:
    user32 = ctypes.WinDLL("user32")
    handle = ctypes.c_void_p(window.native.Handle.ToInt64())
    box = (
        window.native.RestoreBounds if user32.IsIconic(handle) else window.native.Bounds
    )
    scale = user32.GetDpiForWindow(handle) / USER_DEFAULT_SCREEN_DPI
    physical = (box.Width, box.Height, box.X, box.Y)
    width, height, x, y = (_logical(value, scale) for value in physical)
    return {"width": width, "height": height, "x": x, "y": y, "maximized": False}


def _maximized(window: webview.Window, /) -> bool:
    """Whether the window is maximized or, minimized, whether it comes back
    maximized."""
    user32 = ctypes.WinDLL("user32")
    handle = ctypes.c_void_p(window.native.Handle.ToInt64())
    if not user32.IsIconic(handle):
        return bool(user32.IsZoomed(handle))
    placement = Placement(ctypes.sizeof(Placement))
    user32.GetWindowPlacement(handle, ctypes.pointer(placement))
    return bool(placement.flags & WPF_RESTORETOMAXIMIZED)


def show(url: str, title: str, folder: Path, post: Emit, /) -> None:
    """Shows the page in the app window, or in the browser with no WebView2.

    The title bar comes off before the window shows. Once the WebView2 started, the
    drag region of the page turns on and post tells WindowShown. A WebView2 that
    takes no drag region, too old or failed to start, gets the title bar back first.
    A control with no start event keeps the title bar and tells nothing.

    pywebview runs each maximized and restored on a thread of its own, so they can
    come out of order: each reads Windows under one lock, keeps what it read for the
    place saved on closing, and tells WindowResized only once WindowShown went out
    and only when it differs from what post told last.
    """
    if not _webview2():
        webbrowser.open(url)
        close_asked.wait()
        return
    place = _placed(folder) or _first_place()
    window = webview.create_window(
        title,
        url,
        width=place.get("width", SIZE[0]),
        height=place.get("height", SIZE[1]),
        x=place.get("x"),
        y=place.get("y"),
        min_size=SMALLEST,
        maximized=bool(place.get("maximized")),
        background_color=BACKGROUND,
        text_select=True,
        zoomable=True,
    )
    telling = Lock()
    told: bool | None = None
    undos: list[Callable[[], None]] = []

    def tell(chromeless: bool | None = None, /) -> None:
        nonlocal told
        with telling:
            maximized = _maximized(window)
            place.update(maximized=maximized)
            if chromeless is not None:
                post(WindowShown(chromeless, maximized))
                told = maximized
            elif told not in (None, maximized):
                post(WindowResized(maximized))
                told = maximized

    def started(_sender: object, _done: object, /) -> None:
        webview2 = window.native.browser.webview
        try:
            webview2.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True
        except Exception:
            while undos:
                undos.pop()()
        tell(bool(undos))

    def before_show() -> None:
        window.native.browser.webview.CoreWebView2InitializationCompleted += started
        asked = window.native.WindowState
        undos.append(take_off_title_bar(window.native.Handle.ToInt64()))
        window.native.WindowState = asked

    window.events.before_show += before_show
    window.events.shown += lambda: windows.append(window)
    window.events.maximized += tell
    window.events.restored += tell
    window.events.closing += lambda: saved(
        folder, place if place.get("maximized") else _normal_place(window)
    )
    window.events.closed += windows.clear
    webview.start(
        gui="edgechromium", private_mode=False, storage_path=str(folder / WEBVIEW2_DATA)
    )


@runs(RaiseWindow, rail="general")
def raise_window(effect: RaiseWindow, emit: Emit, /) -> None:
    if not windows:
        emit(WindowMissing(effect, "no window"))
        return
    window = windows[0]
    window.restore()
    window.show()
    user32 = ctypes.WinDLL("user32")
    user32.SetForegroundWindow(ctypes.c_void_p(window.native.Handle.ToInt64()))
    emit(WindowRaised(effect))


@runs(CloseWindow, rail="general")
def close_window(_effect: CloseWindow, _emit: Emit, /) -> None:
    for window in windows:
        window.destroy()
    close_asked.set()


@runs(MinimizeWindow, rail="general")
def minimize_window(_effect: MinimizeWindow, _emit: Emit, /) -> None:
    for window in windows:
        window.minimize()


@runs(MaximizeWindow, rail="general")
def maximize_window(effect: MaximizeWindow, _emit: Emit, /) -> None:
    for window in windows:
        if effect.on:
            window.maximize()
        else:
            window.restore()
