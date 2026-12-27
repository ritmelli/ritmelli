import ctypes
import math
import time
import webbrowser
from collections.abc import Callable, Generator
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from threading import Event, Lock, get_ident
from typing import LiteralString

import webview

from ritmelli import diagnostics
from ritmelli.diagnostics.calls import AGAIN_S
from ritmelli.kernel import Emit, runs
from ritmelli.ports.window.chromeless import ScreenInfo, take_off_title_bar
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
from ritmelli.ports.window.tuning import RESTORE_GAP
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
PHYSICAL = "physical"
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
DWORD_MAX = 0xFFFFFFFF
NATIVE = 0xC0000000
E_ABORT = 0x80004004
FAILURES = {
    "RenderProcessExited": "renderer",
    "RenderProcessUnresponsive": "unresponsive",
    "GpuProcessExited": "gpu",
}

windows: list[webview.Window] = []
handle_threads: list[tuple[int, int]] = []
close_asked = Event()


type Bounds = tuple[int, int, int, int]
type Position = tuple[dict[str, int | bool], Bounds | None]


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


def _logical(bounds: Bounds, scale: float, /) -> dict[str, int | bool]:
    x, y, width, height = (round(value / scale) for value in bounds)
    return {"width": width, "height": height, "x": x, "y": y}


def _placed(folder: Path, /) -> Position:
    """Reapply physical bounds only if they still describe the logical placement."""
    user32 = ctypes.WinDLL("user32")
    user32.SetProcessDPIAware()
    scale = user32.GetDpiForSystem() / USER_DEFAULT_SCREEN_DPI
    place = opened(folder)
    match opened(folder / PHYSICAL):
        case {"x": x, "y": y, "width": width, "height": height}:
            box = x, y, width, height
            bounds = box if place | _logical(box, scale) == place else None
        case _:
            bounds = None
    match place:
        case {"width": w, "x": x, "y": y}:
            if bounds:
                left, top, width, _ = bounds
            else:
                left, top, width = int(x * scale), int(y * scale), int(w * scale)
            cx, cy = left + width // 2, top + TITLE_BAR_MIDDLE * scale
            middle = wintypes.POINT(cx, round(cy))
            user32.MonitorFromPoint.restype = wintypes.HMONITOR
            monitor = user32.MonitorFromPoint(middle, MONITOR_DEFAULTTONULL)
            screen = ScreenInfo(ctypes.sizeof(ScreenInfo))
            if monitor and user32.GetMonitorInfoW(
                wintypes.HMONITOR(monitor), ctypes.pointer(screen)
            ):
                return _fit(place, bounds, screen.rcWork, scale)
            del place["x"], place["y"]
        case _:
            pass
    work = wintypes.RECT()
    user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(work), 0)
    return _fit(place, bounds, work, scale)


def _fit(
    place: dict[str, int | bool],
    bounds: Bounds | None,
    work: wintypes.RECT,
    scale: float,
) -> Position:
    """Keep a saved size that fits. Otherwise center the visible window, excluding
    the invisible resize borders from the gap around it."""
    across, down = work.right - work.left, work.bottom - work.top
    border = round(BORDER * scale)
    gap = round(RESTORE_GAP * scale)
    available_width = max(round(SMALLEST[0] * scale), across - 2 * gap + 2 * border)
    available_height = max(round(SMALLEST[1] * scale), down - 2 * gap + border)

    wide, tall = (round(value * scale) for value in VISIBLE)
    wide += 2 * border
    tall += border

    def centered(width: int, height: int) -> Position:
        x = work.left + (across - width) // 2
        y = work.top + max(0, (down - height + border) // 2)
        box = x, y, width, height
        maximized = (
            bool(place.get("maximized")) if place else width < wide or height < tall
        )
        return _logical(box, scale) | {"maximized": maximized}, box

    if place:
        if bounds:
            width, height = bounds[2:]
        else:
            width = int(place.get("width", SIZE[0]) * scale)
            height = int(place.get("height", SIZE[1]) * scale)
        if width <= available_width and height <= available_height:
            if bounds and "x" not in place:
                return centered(width, height)
            return place, bounds
    return centered(min(available_width, wide), min(available_height, tall))


def _save(folder: Path, window: webview.Window, initial: Position, /) -> None:
    place, automatic = initial
    maximized = _maximized(window)
    user32 = ctypes.WinDLL("user32")
    form = window.native
    handle = ctypes.c_void_p(form.Handle.ToInt64())
    box = form.RestoreBounds if maximized or user32.IsIconic(handle) else form.Bounds
    bounds = box.X, box.Y, box.Width, box.Height
    keep_default = maximized and bounds == automatic
    scale = user32.GetDpiForWindow(handle) / USER_DEFAULT_SCREEN_DPI
    data = place if keep_default else _logical(bounds, scale)
    saved(folder, data | {"maximized": maximized})
    saved(folder / PHYSICAL, {} if keep_default else _logical(bounds, 1))


def _maximized(window: webview.Window, /) -> bool:
    """Whether the window is maximized or will return maximized from the taskbar."""
    user32 = ctypes.WinDLL("user32")
    handle = ctypes.c_void_p(window.native.Handle.ToInt64())
    if not user32.IsIconic(handle):
        return bool(user32.IsZoomed(handle))
    placement = Placement(ctypes.sizeof(Placement))
    user32.GetWindowPlacement(handle, ctypes.pointer(placement))
    return bool(placement.flags & WPF_RESTORETOMAXIMIZED)


def _restore(window: webview.Window, bounds: Bounds | None, asked: object, /) -> None:
    if bounds is not None:
        window.native.SetBounds(*bounds)
    window.native.WindowState = asked


@contextmanager
def _recorded(where: LiteralString, /) -> Generator[None]:
    """Wraps what .NET calls. An error that goes back to .NET reaches nothing that the
    app hears, so it becomes a fault here."""
    try:
        yield
    except Exception as error:
        diagnostics.fault(error, where)


def _watch_page(
    webview2: "webview.WebView2",
    done: "webview.CoreWebView2InitializationCompletedEventArgs",
    /,
) -> None:
    """Tells why the page did not start or, once it did, how each process of it fails.
    A window that closes first ends the start with E_ABORT, which is no failure.
    WebView2 repeats the event for as long as a page does not answer, so the same
    failure is told once in AGAIN_S."""
    if (error := done.InitializationException) is not None:
        if error.HResult & DWORD_MAX != E_ABORT:
            diagnostics.fault(error, "window.started")
        return
    opened_at = time.monotonic()
    told_at: dict[tuple[str, int], float] = {}

    @_recorded("window.page_failed")
    def failed(
        _sender: object, failure: "webview.CoreWebView2ProcessFailedEventArgs", /
    ) -> None:
        kind, code = str(failure.ProcessFailedKind), failure.ExitCode & DWORD_MAX
        now = time.monotonic()
        if now - told_at.get((kind, code), -math.inf) < AGAIN_S:
            return
        told_at[kind, code] = now
        which = {FAILURES[kind]: 1} if kind in FAILURES else {}
        diagnostics.child(
            "page", opens=code >= NATIVE, seconds=now - opened_at, exit=code, **which
        )

    webview2.CoreWebView2.ProcessFailed += failed


@_recorded("window.closed")
def _closed(_sender: object, closed: "webview.FormClosedEventArgs", /) -> None:
    """FormClosing comes while another program can still cancel the end of the session.
    This one comes once it is certain."""
    if str(closed.CloseReason) == "WindowsShutDown":
        diagnostics.ended("session")


def show(url: str, title: str, folder: Path, post: Emit, /) -> None:
    """Shows the page in the app window, or in the browser with no WebView2.

    The title bar comes off before the window shows. Once the WebView2 started, the
    drag region of the page turns on and post tells WindowShown. A WebView2 that
    takes no drag region, too old or failed to start after the window was made, gets
    the title bar back first. A control with no start event keeps the title bar and
    tells nothing.

    pywebview asks for the start before started is added, and nobody here heard one
    that failed at once. Asked again, WebView2 tells that failure again and does not
    repeat a start that goes on.

    pywebview runs each maximized and restored on a thread of its own, so they can
    come out of order. Each reads Windows under one lock and tells WindowResized
    only after WindowShown and only when the state differs from the last report.
    Closing can run before either thread reports the change, so it reads Windows
    directly and saves the bounds the window will have when restored.
    """
    if not _webview2():
        webbrowser.open(url)
        close_asked.wait()
        return
    place, bounds = _placed(folder)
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
            if chromeless is not None:
                post(WindowShown(chromeless, maximized))
                told = maximized
            elif told not in (None, maximized):
                post(WindowResized(maximized))
                told = maximized

    @_recorded("window.started")
    def started(
        _sender: object,
        done: "webview.CoreWebView2InitializationCompletedEventArgs",
        /,
    ) -> None:
        webview2 = window.native.browser.webview
        try:
            webview2.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True
        except Exception:
            while undos:
                undos.pop()()
        tell(bool(undos))
        _watch_page(webview2, done)

    def before_show() -> None:
        webview2, asked = window.native.browser.webview, window.native.WindowState
        webview2.CoreWebView2InitializationCompleted += started
        undos.append(
            take_off_title_bar(
                window.native.Handle.ToInt64(), webview2.Handle.ToInt64()
            )
        )
        webview2.EnsureCoreWebView2Async(None)
        _restore(window, bounds, asked)

    window.events.before_show += before_show
    _listed(window)
    window.events.maximized += tell
    window.events.restored += tell
    _remember(folder, window, place)
    webview.start(
        gui="edgechromium", private_mode=False, storage_path=str(folder / WEBVIEW2_DATA)
    )


def _listed(window: webview.Window, /) -> None:
    """Lists the window once it shows, with its handle and its thread for hung(). Both
    come from before_show, since shown and closed run on threads of their own. So shown
    can come after closed, or in the middle of it, and then leaves hung() nothing. It
    also hears why the window closes, from before_show on, the first moment its form can
    be reached."""
    own: list[tuple[int, int]] = []

    def before_show() -> None:
        window.native.FormClosed += _closed
        own.append((window.native.Handle.ToInt64(), get_ident()))

    def closed() -> None:
        own.clear()
        handle_threads.clear()

    window.events.before_show += before_show
    window.events.shown += lambda: windows.append(window)
    window.events.shown += lambda: handle_threads.extend(own)
    window.events.closed += closed
    window.events.closed += windows.clear


def hung() -> int | None:
    """The ident of the thread of a window that Windows says does not respond. Windows
    answers for the window, so this never waits for it."""
    stuck = (
        thread
        for handle, thread in handle_threads
        if ctypes.windll.user32.IsHungAppWindow(ctypes.c_void_p(handle))
    )
    return next(stuck, None)


def _remember(
    folder: Path, window: webview.Window, place: dict[str, int | bool]
) -> None:
    automatic: Bounds | None = None

    def capture() -> None:
        nonlocal automatic
        box = window.native.RestoreBounds
        automatic = box.X, box.Y, box.Width, box.Height

    if "x" not in place:
        window.events.before_show += capture
    window.events.closing += lambda: _save(folder, window, (place, automatic))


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
