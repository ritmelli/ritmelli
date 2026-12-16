import ctypes
import json
import sys
import threading
import webbrowser
from collections.abc import Callable
from contextlib import nullcontext
from ctypes import wintypes
from pathlib import Path
from queue import SimpleQueue
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
import webview
from webview.event import Event as Fired

from ritmelli.kernel import Event
from ritmelli.ports.window import run
from ritmelli.ports.window.effects import (
    CloseWindow,
    RaiseWindow,
    WindowMissing,
    WindowRaised,
)

URL = "http://127.0.0.1:1234/"
HWND = 0x10E2A
CLIENTS = r"SOFTWARE\Microsoft\EdgeUpdate\Clients"
WOW64 = r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients"
CHANNELS = (
    "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
    "{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}",
    "{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}",
    "{65C35B14-6C1D-4122-AC46-7148CC9D6497}",
)
NAMES = "before_show shown maximized restored closing closed"
DISPLAY_WIDTH = 1920
WORK = (0, 0, 1440, 852)
DPI = 144
SYSTEM_DPI = 96


def opened_at(
    width: int, height: int, x: int | None, y: int | None, *, maximized: bool
) -> dict[str, object]:
    return {
        "width": width,
        "height": height,
        "x": x,
        "y": y,
        "min_size": (720, 540),
        "maximized": maximized,
        "background_color": run.BACKGROUND,
        "text_select": True,
        "zoomable": True,
    }


class Registry(ModuleType):
    HKEY_LOCAL_MACHINE = "HKLM"
    HKEY_CURRENT_USER = "HKCU"

    def __init__(self, versions: dict[str, str]) -> None:
        super().__init__("winreg")
        self.versions = versions
        self.opened: list[str] = []

    def OpenKey(self, root: str, key: str) -> nullcontext[str]:
        self.opened.append(rf"{root}\{key}")
        if self.opened[-1] not in self.versions:
            raise FileNotFoundError(self.opened[-1])
        return nullcontext(self.opened[-1])

    def QueryValueEx(self, key: str, name: str) -> tuple[str, int]:
        if name != "pv":
            raise FileNotFoundError(name)
        return self.versions[key], 1


class Waiting(threading.Event):
    def __init__(self) -> None:
        super().__init__()
        self.entered: SimpleQueue[bool] = SimpleQueue()

    def wait(self, timeout: float | None = None) -> bool:
        self.entered.put(True)
        return super().wait(timeout)


class Placement(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.UINT),
        ("flags", wintypes.UINT),
        ("showCmd", wintypes.UINT),
        ("ptMinPosition", wintypes.POINT),
        ("ptMaxPosition", wintypes.POINT),
        ("rcNormalPosition", wintypes.RECT),
    ]


class Window:
    def __init__(self, done: list[object], scale: float = 1.0) -> None:
        self.events = SimpleNamespace(
            **{name: Fired(self, True) for name in NAMES.split()}
        )
        settings = SimpleNamespace(IsNonClientRegionSupportEnabled=False)
        webview2 = SimpleNamespace(
            CoreWebView2=SimpleNamespace(Settings=settings),
            CoreWebView2InitializationCompleted=Fired(self, True),
        )
        self.native = SimpleNamespace(
            Handle=SimpleNamespace(ToInt64=lambda: HWND),
            Bounds=SimpleNamespace(X=-8, Y=-8, Width=1920, Height=1032),
            browser=SimpleNamespace(webview=webview2),
        )
        self.done, self.scale = done, scale
        self.minimized = False
        self.zoomed, self.placement_flags = False, 0

    @property
    def width(self) -> int:
        return int(self.native.Bounds.Width / self.scale)

    @property
    def height(self) -> int:
        return int(self.native.Bounds.Height / self.scale)

    @property
    def x(self) -> int:
        return int(self.native.Bounds.X / self.scale)

    @property
    def y(self) -> int:
        return int(self.native.Bounds.Y / self.scale)

    def webview2_started(self) -> None:
        self.native.browser.webview.CoreWebView2InitializationCompleted.set(None, None)

    def take_off_title_bar(self, handle: int, /) -> Callable[[], None]:
        self.done.append(("title bar off", handle))
        self.native.WindowState = False
        return lambda: self.done.append("title bar back")

    def is_zoomed(self, hwnd: ctypes.c_void_p) -> int:
        return int(hwnd.value == HWND and self.zoomed)

    def placement(self, hwnd: ctypes.c_void_p, placement: Any) -> int:
        read = Placement.from_address(ctypes.addressof(placement.contents))
        if hwnd.value == HWND and read.length == ctypes.sizeof(Placement):
            read.flags = self.placement_flags
        return 1

    def minimize(self) -> None:
        self.done.append("minimize")

    def maximize(self) -> None:
        self.done.append("maximize")

    def restore(self) -> None:
        self.done.append("restore")

    def show(self) -> None:
        self.done.append("show")

    def destroy(self) -> None:
        self.done.append("destroy")
        self.events.closing.set()
        self.events.closed.set()


def since_start(done: list[object]) -> list[object]:
    start = next(i for i, each in enumerate(done) if isinstance(each, dict))
    return [each for each in done[start + 1 :] if each != "user32"]


class User32:
    def __init__(
        self,
        name: str,
        done: list[object],
        window: Window,
        work: tuple[int, int, int, int],
        dpi: int,
    ) -> None:
        self.done, self.window, self.work, self.dpi = done, window, work, dpi
        self.dpi_aware = False
        done.append(name)

    def SetForegroundWindow(self, hwnd: ctypes.c_void_p) -> None:
        self.done.append(hwnd.value)

    def MonitorFromPoint(self, point: wintypes.POINT, flags: int) -> int:
        self.done.append((point.x, point.y, flags))
        return int(point.x < DISPLAY_WIDTH)

    def IsIconic(self, hwnd: ctypes.c_void_p) -> int:
        return int(hwnd.value == HWND and self.window.minimized)

    def IsZoomed(self, hwnd: ctypes.c_void_p) -> int:
        return self.window.is_zoomed(hwnd)

    def GetWindowPlacement(self, hwnd: ctypes.c_void_p, placement: Any) -> int:
        return self.window.placement(hwnd, placement)

    def GetDpiForWindow(self, hwnd: ctypes.c_void_p) -> int:
        return self.dpi if hwnd.value == HWND else 0

    def SetProcessDPIAware(self) -> int:
        self.dpi_aware = True
        return 1

    def GetDpiForSystem(self) -> int:
        return self.dpi if self.dpi_aware else SYSTEM_DPI

    def SystemParametersInfoW(
        self, action: int, param: int, out: Any, flags: int
    ) -> int:
        if (action, param, flags) == (0x30, 0, 0):
            area = ctypes.cast(out, ctypes.POINTER(wintypes.RECT)).contents
            area.left, area.top, area.right, area.bottom = self.work
        return 1


def lived(
    monkeypatch: pytest.MonkeyPatch,
    folder: Path,
    life: Callable[[Window], None],
    posting: Callable[[], None] = lambda: None,
    *,
    work: tuple[int, int, int, int] = WORK,
    dpi: int = SYSTEM_DPI,
) -> list[object]:
    done: list[object] = []
    window = Window(done, dpi / SYSTEM_DPI)

    def create_window(title: str, url: str, **options: Any) -> Window:
        done.append((title, url, options))
        window.zoomed = window.native.WindowState = bool(options["maximized"])
        window.native.Bounds = SimpleNamespace(
            X=int((options["x"] or 0) * window.scale),
            Y=int((options["y"] or 0) * window.scale),
            Width=int(options["width"] * window.scale),
            Height=int(options["height"] * window.scale),
        )
        return window

    def start(**options: object) -> None:
        done.append(options)
        life(window)

    def no_browser(url: str) -> bool:
        raise AssertionError(f"the browser opened {url}")

    def dll(name: str) -> User32:
        return User32(name, done, window, work, dpi)

    canary = rf"HKCU\{CLIENTS}\{CHANNELS[3]}"
    monkeypatch.setitem(sys.modules, "winreg", Registry({canary: "120.0.2210.91"}))
    monkeypatch.setattr(webview, "create_window", create_window)
    monkeypatch.setattr(webview, "start", start)
    monkeypatch.setattr(webbrowser, "open", no_browser)
    monkeypatch.setattr(ctypes, "WinDLL", dll, raising=False)
    monkeypatch.setattr(run, "windows", [])
    monkeypatch.setattr(run, "close_asked", threading.Event())
    monkeypatch.setattr(run, "take_off_title_bar", window.take_off_title_bar)
    run.show(URL, "Ritmelli", folder, lambda event: posting() or done.append(event))
    return done


def test_with_no_webview2_the_browser_opens_and_show_waits_for_close_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = Registry({rf"HKLM\{WOW64}\{CHANNELS[0]}": "0.0.0.0"})
    opened: SimpleQueue[str] = SimpleQueue()
    created: list[object] = []
    waiting = Waiting()
    events: list[Event] = []

    def create_window(*args: object, **_: object) -> None:
        created.append(args)

    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setattr(webbrowser, "open", opened.put)
    monkeypatch.setattr(webview, "create_window", create_window)
    monkeypatch.setattr(run, "windows", [])
    monkeypatch.setattr(run, "close_asked", waiting)
    shown = threading.Thread(
        target=run.show, args=(URL, "Ritmelli", tmp_path, events.append), daemon=True
    )
    shown.start()
    assert opened.get(timeout=1) == URL
    assert waiting.entered.get(timeout=1) and shown.is_alive()
    run.close_window(CloseWindow(), events.append)
    shown.join(1)
    assert not shown.is_alive() and created == events == []
    places = (f"HKLM\\{WOW64}", f"HKLM\\{CLIENTS}", f"HKCU\\{CLIENTS}")
    assert registry.opened == [rf"{p}\{c}" for p in places for c in CHANNELS]


def test_with_nothing_saved_the_window_opens_centered_and_lives_until_close_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[Event] = []

    def life(window: Window) -> None:
        window.events.shown.set()
        run.close_window(CloseWindow(), events.append)

    assert lived(monkeypatch, tmp_path, life) == [
        "user32",
        ("Ritmelli", URL, opened_at(1334, 797, 53, 31, maximized=False)),
        {
            "gui": "edgechromium",
            "private_mode": False,
            "storage_path": str(tmp_path / "janela"),
        },
        "destroy",
        "user32",
    ]


def test_only_a_shown_window_comes_to_the_front_by_its_handle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = (RaiseWindow(), RaiseWindow(), RaiseWindow())
    events: list[Event] = []

    def life(window: Window) -> None:
        run.raise_window(asked[0], events.append)
        window.events.shown.set()
        run.raise_window(asked[1], events.append)
        window.events.closed.set()
        run.raise_window(asked[2], events.append)

    assert lived(monkeypatch, tmp_path, life)[3:] == ["restore", "show", "user32", HWND]
    assert events == [
        WindowMissing(asked[0], "no window"),
        WindowRaised(asked[1]),
        WindowMissing(asked[2], "no window"),
    ]


def test_a_window_opens_where_it_was_and_saves_where_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "janela.json"
    file.write_bytes(
        b'{"largura": 1000, "altura": 700, "x": 40, "y": 50, "maximizada": false}'
    )
    events: list[Event] = []

    def life(window: Window) -> None:
        window.events.shown.set()
        window.zoomed = True
        window.events.maximized.set()
        window.zoomed = False
        window.events.restored.set()
        window.events.restored.set()
        window.native.Bounds = SimpleNamespace(X=10, Y=20, Width=900, Height=600)
        run.close_window(CloseWindow(), events.append)

    assert lived(monkeypatch, tmp_path, life)[:3] == [
        "user32",
        (540, 70, 0),
        ("Ritmelli", URL, opened_at(1000, 700, 40, 50, maximized=False)),
    ]
    assert json.loads(file.read_bytes()) == {
        "largura": 900,
        "altura": 600,
        "x": 10,
        "y": 20,
        "maximizada": False,
    }


def test_a_place_on_no_display_is_dropped_and_a_maximized_window_keeps_its_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "janela.json"
    file.write_bytes(
        b'{"largura": 1000, "altura": 700, "x": 3000, "y": 50, "maximizada": false}'
    )
    events: list[Event] = []

    def life(window: Window) -> None:
        window.events.shown.set()
        window.zoomed = True
        window.events.maximized.set()
        window.events.maximized.set()
        run.close_window(CloseWindow(), events.append)

    assert lived(monkeypatch, tmp_path, life)[:3] == [
        "user32",
        (3500, 70, 0),
        ("Ritmelli", URL, opened_at(1000, 700, None, None, maximized=False)),
    ]
    assert json.loads(file.read_bytes()) == {
        "largura": 1000,
        "altura": 700,
        "maximizada": True,
    }


def test_a_window_closed_minimized_saves_the_place_it_had_before_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "janela.json"
    file.write_bytes(b'{"maximizada": false}')
    events: list[Event] = []

    def life(window: Window) -> None:
        window.events.shown.set()
        window.native.RestoreBounds = SimpleNamespace(
            X=301, Y=151, Width=1351, Height=961
        )
        window.minimized = True
        run.close_window(CloseWindow(), events.append)

    lived(monkeypatch, tmp_path, life, dpi=DPI)
    assert json.loads(file.read_bytes()) == {
        "largura": 901,
        "altura": 641,
        "x": 201,
        "y": 101,
        "maximizada": False,
    }
