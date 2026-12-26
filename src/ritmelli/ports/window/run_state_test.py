import json
from pathlib import Path

import pytest

from ritmelli.diagnostics.calls import Record
from ritmelli.kernel import Event
from ritmelli.ports.window import run
from ritmelli.ports.window.effects import (
    CloseWindow,
    MaximizeWindow,
    MinimizeWindow,
    WindowResized,
    WindowShown,
)
from ritmelli.ports.window.run_test import HWND, Window, lived, since_start


def test_only_a_shown_window_goes_down_to_the_taskbar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[Event] = []

    def life(window: Window) -> None:
        run.minimize_window(MinimizeWindow(), events.append)
        window.events.shown.set()
        run.minimize_window(MinimizeWindow(), events.append)

    assert since_start(lived(monkeypatch, tmp_path, life)) == ["minimize"]


def test_on_maximizes_the_window_and_off_restores_it_from_either_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[Event] = []

    def life(window: Window) -> None:
        window.events.shown.set()
        for on in (True, True, False, False, True):
            run.maximize_window(MaximizeWindow(on), events.append)

    assert since_start(lived(monkeypatch, tmp_path, life)) == [
        "maximize",
        "maximize",
        "restore",
        "restore",
        "maximize",
    ]


def test_a_window_opened_maximized_tells_it_once_its_webview2_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "janela.json").write_bytes(b'{"maximizada": true}')

    def life(window: Window) -> None:
        window.events.before_show.set()
        assert window.native.WindowState is True
        window.events.maximized.set()
        window.webview2_started()
        settings = window.native.browser.webview.CoreWebView2.Settings
        assert settings.IsNonClientRegionSupportEnabled is True
        window.events.maximized.set()
        window.zoomed = False
        window.events.restored.set()
        box = window.native.Bounds
        assert (box.Width - 14, box.Height - 7) == (1318, 790)

    assert since_start(lived(monkeypatch, tmp_path, life, work=(0, 0, 1366, 900))) == [
        ("title bar off", HWND),
        WindowShown(True, True),
        WindowResized(False),
    ]


def test_a_webview2_that_failed_to_start_gets_the_title_bar_back_and_tells_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[Record]
) -> None:
    def life(window: Window) -> None:
        window.native.browser.webview.CoreWebView2 = None
        window.events.before_show.set()
        window.webview2_started(FileNotFoundError(2, "no runtime"))

    assert since_start(lived(monkeypatch, tmp_path, life)) == [
        ("title bar off", HWND),
        "title bar back",
        WindowShown(False, False),
    ]
    told = [(each["where"], each["opens"], each["fault"]["type"]) for each in recorded]
    assert told == [("window.started", True, "FileNotFoundError")]


def test_a_resize_tells_only_a_change_of_what_windows_reads_and_so_saves_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "janela.json"
    file.write_bytes(b'{"maximizada": false}')
    events: list[Event] = []

    def life(window: Window) -> None:
        window.events.before_show.set()
        assert window.native.WindowState is False
        window.webview2_started()
        window.events.shown.set()
        window.zoomed = True
        window.events.maximized.set()
        window.events.maximized.set()
        window.zoomed = False
        window.events.restored.set()
        window.events.maximized.set()
        run.close_window(CloseWindow(), events.append)

    assert since_start(lived(monkeypatch, tmp_path, life)) == [
        ("title bar off", HWND),
        WindowShown(True, False),
        WindowResized(True),
        WindowResized(False),
        "destroy",
    ]
    assert json.loads(file.read_bytes())["maximizada"] is False


def test_a_minimized_window_reads_whether_it_comes_back_maximized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "janela.json"
    file.write_bytes(b'{"maximizada": false}')
    events: list[Event] = []

    def life(window: Window) -> None:
        window.events.before_show.set()
        window.webview2_started()
        window.events.shown.set()
        window.minimized = True
        for flags in (2, 1, 2):
            window.placement_flags = flags
            window.events.maximized.set()
        run.close_window(CloseWindow(), events.append)

    assert since_start(lived(monkeypatch, tmp_path, life)) == [
        ("title bar off", HWND),
        WindowShown(True, False),
        WindowResized(True),
        WindowResized(False),
        WindowResized(True),
        "destroy",
    ]
    assert json.loads(file.read_bytes()) == {"maximizada": True}
