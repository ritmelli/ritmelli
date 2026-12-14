import ctypes
import webbrowser
from ctypes import wintypes
from pathlib import Path
from threading import Event

import webview

from ritmelli.kernel import Emit, runs
from ritmelli.ports.window.effects import (
    CloseWindow,
    MaximizeWindow,
    MinimizeWindow,
    RaiseWindow,
    WindowMissing,
    WindowRaised,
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
SIZE = (1280, 820)
SMALLEST = (720, 540)
BACKGROUND = "#0a0f1a"
TITLE_BAR_MIDDLE = 20
MONITOR_DEFAULTTONULL = 0
USER_DEFAULT_SCREEN_DPI = 96

windows: list[webview.Window] = []
close_asked = Event()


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


def _normal_place(window: webview.Window, /) -> dict[str, int | bool]:
    user32 = ctypes.WinDLL("user32")
    handle = ctypes.c_void_p(window.native.Handle.ToInt64())
    if user32.IsIconic(handle):
        before = window.native.RestoreBounds
        scale = user32.GetDpiForWindow(handle) / USER_DEFAULT_SCREEN_DPI
        physical = (before.Width, before.Height, before.X, before.Y)
        width, height, x, y = (int(value / scale) for value in physical)
    else:
        width, height, x, y = window.width, window.height, window.x, window.y
    return {"width": width, "height": height, "x": x, "y": y, "maximized": False}


def show(url: str, title: str, folder: Path, /) -> None:
    if not _webview2():
        webbrowser.open(url)
        close_asked.wait()
        return
    place = {"maximized": True} | _placed(folder)
    window = webview.create_window(
        title,
        url,
        width=place.get("width", SIZE[0]),
        height=place.get("height", SIZE[1]),
        x=place.get("x"),
        y=place.get("y"),
        min_size=SMALLEST,
        maximized=bool(place["maximized"]),
        background_color=BACKGROUND,
        text_select=True,
        zoomable=True,
    )
    window.events.shown += lambda: windows.append(window)
    window.events.maximized += lambda: place.update(maximized=True)
    window.events.restored += lambda: place.update(maximized=False)
    window.events.closing += lambda: saved(
        folder, place if place["maximized"] else _normal_place(window)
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
