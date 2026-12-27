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
    workers: tuple[str, ...] = ()
    failed_at_once: Exception | None = None

    def __init__(self, done: list[object]) -> None:
        self.events = SimpleNamespace(
            **{name: Fired(self, name not in self.workers) for name in NAMES.split()}
        )
        settings = SimpleNamespace(IsNonClientRegionSupportEnabled=False)
        webview2 = SimpleNamespace(
            Handle=SimpleNamespace(ToInt64=lambda: HWND + 1),
            CoreWebView2=SimpleNamespace(
                Settings=settings, ProcessFailed=Fired(self, True)
            ),
            CoreWebView2InitializationCompleted=Fired(self, True),
            EnsureCoreWebView2Async=self.start_again,
        )
        self.native = SimpleNamespace(
            SetBounds=self.set_bounds,
            Handle=SimpleNamespace(ToInt64=lambda: HWND),
            browser=SimpleNamespace(webview=webview2),
            FormClosed=Fired(self, True),
        )
        self.done = done
        self.minimized = False
        self.zoomed: bool
        self.placement_flags = 0

    def set_bounds(self, x: int, y: int, width: int, height: int) -> None:
        self.native.Bounds = SimpleNamespace(X=x, Y=y, Width=width, Height=height)
        if not self.events.before_show.is_set():
            self.native.RestoreBounds = self.native.Bounds

    def before_show(self, *, maximized: bool) -> SimpleNamespace:
        self.events.before_show.set()
        assert self.native.WindowState is maximized
        return self.native.Bounds

    def start_again(self, environment: None, /) -> None:
        if self.failed_at_once is not None:
            self.webview2_started(self.failed_at_once)

    def webview2_started(self, error: Exception | None = None) -> None:
        webview2 = self.native.browser.webview
        done = SimpleNamespace(InitializationException=error)
        webview2.CoreWebView2InitializationCompleted.set(webview2, done)

    def take_off_title_bar(self, handle: int, view: int, /) -> Callable[[], None]:
        assert view == HWND + 1
        self.done.append(("title bar off", handle))
        self.native.WindowState = False
        return self.put_title_bar_back

    def put_title_bar_back(self) -> None:
        self.done.append("title bar back")
        if not self.events.before_show.is_set():
            self.native.WindowState = False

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


def expect_bounds(expected: run.Bounds, *, maximized: bool) -> Callable[[Window], None]:
    def check(window: Window) -> None:
        box = window.before_show(maximized=maximized)
        assert (box.X, box.Y, box.Width, box.Height) == expected

    return check


def since_start(done: list[object]) -> list[object]:
    return [each for each in done[3:] if each != "user32"]


class Screen:
    def __init__(self, work: tuple[int, int, int, int], dpi: int) -> None:
        self.work, self.dpi = work, dpi
        self.aware = False

    def SetProcessDPIAware(self) -> None:
        self.aware = True

    def GetDpiForSystem(self) -> int:
        return self.dpi if self.aware else SYSTEM_DPI

    def SystemParametersInfoW(self, op: int, arg: int, out: Any, flags: int) -> None:
        if (op, arg, flags) == (0x30, 0, 0):
            area = ctypes.cast(out, ctypes.POINTER(wintypes.RECT)).contents
            area.left, area.top, area.right, area.bottom = self.work


def lived(
    monkeypatch: pytest.MonkeyPatch,
    folder: Path,
    life: Callable[[Window], None],
    posting: Callable[[], None] = lambda: None,
    *,
    work: run.Bounds = (0, 0, 1440, 852),
    dpi: int = SYSTEM_DPI,
    display: tuple[int, int] | None = None,
    primary: run.Bounds | None = None,
) -> list[object]:
    done: list[object] = []
    window = Window(done)
    scale = dpi / SYSTEM_DPI

    def create_window(title: str, url: str, **options: Any) -> Window:
        done.append((title, url, options))
        window.zoomed = window.native.WindowState = bool(options["maximized"])
        keys = ("x", "y", "width", "height")
        window.set_bounds(*(int((options[k] or 0) * scale) for k in keys))
        return window

    def start(**options: object) -> None:
        done.append(options)
        life(window)

    def no_browser(url: str) -> bool:
        raise AssertionError(f"the browser opened {url}")

    class User32(Screen):
        def __init__(self, name: str) -> None:
            done.append(name)
            super().__init__(primary or work, dpi)

        def SetForegroundWindow(self, hwnd: ctypes.c_void_p) -> None:
            done.append(hwnd.value)

        @staticmethod
        def MonitorFromPoint(point: wintypes.POINT, flags: int) -> int:
            assert (
                getattr(User32.MonitorFromPoint, "restype", None) is wintypes.HMONITOR
            )
            done.append((point.x, point.y, flags))
            right, bottom = display or work[2:]
            return int(work[0] <= point.x < right and 0 <= point.y < bottom)

        def GetMonitorInfoW(self, monitor: ctypes.c_void_p, out: Any) -> int:
            info = out.contents
            assert monitor.value == 1 and info.cbSize == ctypes.sizeof(info)
            info.rcWork = wintypes.RECT(*work)
            return 1

        def IsIconic(self, hwnd: ctypes.c_void_p) -> int:
            return int(hwnd.value == HWND and window.minimized)

        IsZoomed = staticmethod(window.is_zoomed)
        GetWindowPlacement = staticmethod(window.placement)

        def GetDpiForWindow(self, hwnd: ctypes.c_void_p) -> int:
            return dpi if hwnd.value == HWND else 0

    canary = rf"HKCU\{CLIENTS}\{CHANNELS[3]}"
    monkeypatch.setitem(sys.modules, "winreg", Registry({canary: "120.0.2210.91"}))
    monkeypatch.setattr(webview, "create_window", create_window)
    monkeypatch.setattr(webview, "start", start)
    monkeypatch.setattr(webbrowser, "open", no_browser)
    monkeypatch.setattr(ctypes, "WinDLL", User32, raising=False)
    monkeypatch.setattr(run, "windows", [])
    monkeypatch.setattr(run, "handle_threads", [])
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
        box = window.before_show(maximized=False)
        assert (box.X + 7, box.Y, box.Width - 14, box.Height - 7) == (60, 31, 1320, 790)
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
        ("title bar off", HWND),
        "destroy",
        "user32",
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
        box = window.before_show(maximized=False)
        read = tuple(int(n / 1.25) for n in (box.X, box.Y, box.Width, box.Height))
        assert read == (40, 49, 1000, 700)
        window.events.shown.set()
        window.zoomed = True
        window.events.maximized.set()
        window.zoomed = False
        window.events.restored.set()
        window.events.restored.set()
        window.set_bounds(12, 25, 1125, 750)
        run.close_window(CloseWindow(), events.append)

    assert lived(monkeypatch, tmp_path, life, dpi=120, work=(0, 0, 1920, 1020))[:3] == [
        "user32",
        (675, 87, 0),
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
    lived(monkeypatch, tmp_path, Window.destroy)
    file = tmp_path / "janela.json"
    file.write_bytes(
        b'{"largura": 1000, "altura": 700, "x": 3000, "y": 50, "maximizada": false}'
    )
    events: list[Event] = []

    def life(window: Window) -> None:
        initial = window.native.Bounds
        assert window.before_show(maximized=False) == initial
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
    assert run.opened(tmp_path / run.PHYSICAL) == {}

    def move(window: Window) -> None:
        window.before_show(maximized=True)
        window.zoomed = False
        window.events.restored.set()
        window.set_bounds(-2962, 54, 2924, 1440)
        window.events.closing.set()

    work = (0, 0, 3000, 1892)
    lived(monkeypatch, tmp_path, move, dpi=216, work=work)
    reopen = expect_bounds((38, 234, 2924, 1440), maximized=False)
    lived(monkeypatch, tmp_path, reopen, dpi=216, work=work)

    def resize_on_second_display(window: Window) -> None:
        window.before_show(maximized=False)
        window.set_bounds(-2750, 54, 2500, 1826)
        window.events.closing.set()

    taller = (0, 0, 3000, 1918)
    lived(monkeypatch, tmp_path, resize_on_second_display, dpi=216, work=taller)
    kept = expect_bounds((250, 54, 2500, 1826), maximized=False)
    lived(monkeypatch, tmp_path, kept, dpi=216, work=taller)


def test_a_window_closed_minimized_saves_the_place_it_had_before_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "janela.json"
    file.write_bytes(b'{"maximizada": false}')
    events: list[Event] = []

    def life(window: Window) -> None:
        window.events.shown.set()
        window.native.RestoreBounds = SimpleNamespace(
            X=300, Y=150, Width=1350, Height=960
        )
        window.minimized = True
        run.close_window(CloseWindow(), events.append)

    lived(monkeypatch, tmp_path, life, dpi=DPI)
    assert json.loads(file.read_bytes()) == {
        "largura": 900,
        "altura": 640,
        "x": 200,
        "y": 100,
        "maximizada": False,
    }
