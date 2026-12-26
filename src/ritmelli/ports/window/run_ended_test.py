import json
import math
from enum import Enum
from pathlib import Path
from types import SimpleNamespace
from typing import Any, override

import pytest

from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.trace_test import SECRETS
from ritmelli.ports.window import run
from ritmelli.ports.window.effects import WindowShown
from ritmelli.ports.window.run_test import HWND, Window, lived, since_start


class Kind(Enum):
    BrowserProcessExited = 0
    RenderProcessExited = 1
    RenderProcessUnresponsive = 2
    FrameRenderProcessExited = 3
    UtilityProcessExited = 4
    GpuProcessExited = 6

    @override
    def __str__(self) -> str:
        return self.name


class Broken:
    @property
    def ProcessFailedKind(self) -> Kind:
        return planted()


def planted(*_: object) -> Any:
    raise OSError(5, " ".join(SECRETS), SECRETS[0])


def fail(window: Window, kind: Kind, code: int, /) -> None:
    text = dict.fromkeys(("ProcessDescription", "FailureSourceModulePath"), SECRETS[6])
    failure = SimpleNamespace(ProcessFailedKind=kind, ExitCode=code, **text)
    webview2 = window.native.browser.webview
    webview2.CoreWebView2.ProcessFailed.set(webview2, failure)


def test_a_process_of_the_page_that_fails_is_told_by_its_kind_and_its_exit_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded: list[Record],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(0)
    clock = [100.0]
    monkeypatch.setattr(run, "time", SimpleNamespace(monotonic=lambda: clock[0]))

    def life(window: Window) -> None:
        window.events.before_show.set()
        window.webview2_started()
        clock[0] += 312.5
        fail(window, Kind.RenderProcessExited, 1)
        fail(window, Kind.RenderProcessExited, -0x3FFFFFFB)
        fail(window, Kind.GpuProcessExited, -0x40000000)
        fail(window, Kind.GpuProcessExited, -0x40000001)
        fail(window, Kind.RenderProcessUnresponsive, 259)
        fail(window, Kind.BrowserProcessExited, 1)
        fail(window, Kind.UtilityProcessExited, -0x3FFFFFFB)
        fail(window, Kind.FrameRenderProcessExited, 1)

    lived(monkeypatch, tmp_path, life)
    lived_for = {"seconds": 312.5}
    assert {(each["kind"], each["process"]) for each in recorded} == {("child", "page")}
    assert [(each["opens"], each["numbers"]) for each in recorded] == [
        (False, {"renderer": 1, "exit": 1, **lived_for}),
        (True, {"renderer": 1, "exit": 0xC0000005, **lived_for}),
        (True, {"gpu": 1, "exit": 0xC0000000, **lived_for}),
        (False, {"gpu": 1, "exit": 0xBFFFFFFF, **lived_for}),
        (False, {"unresponsive": 1, "exit": 259, **lived_for}),
        (False, {"exit": 1, **lived_for}),
        (True, {"exit": 0xC0000005, **lived_for}),
        (False, {"exit": 1, **lived_for}),
    ]
    assert not caplog.records
    assert not [each for each in SECRETS if each in json.dumps(recorded)]


def test_a_failure_that_comes_again_is_told_once_in_each_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: list[Record]
) -> None:
    clock = [0.0]
    monkeypatch.setattr(run, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(run, "AGAIN_S", 30)

    def life(window: Window) -> None:
        window.events.before_show.set()
        window.webview2_started()
        for now in range(0, 80, 10):
            clock[0] = now
            fail(window, Kind.RenderProcessUnresponsive, 259)
        for now, kind, code in (
            (100, Kind.GpuProcessExited, 1),
            (110, Kind.RenderProcessExited, 1),
            (111, Kind.RenderProcessExited, 1),
            (112, Kind.UtilityProcessExited, -0x3FFFFFFB),
            (113, Kind.UtilityProcessExited, -0x3FFFFFFB),
            (math.nextafter(130, 0), Kind.GpuProcessExited, 1),
            (130, Kind.GpuProcessExited, 1),
        ):
            clock[0] = now
            fail(window, kind, code)

    lived(monkeypatch, tmp_path, life)
    told = [each["numbers"]["seconds"] for each in recorded]
    assert told == [0, 30, 60, 100, 110, 112, 130]


def test_an_error_in_what_dotnet_calls_is_told_and_goes_no_further(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded: list[Record],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(0)

    def life(window: Window) -> None:
        window.events.before_show.set()
        window.webview2_started()
        webview2 = window.native.browser.webview
        for failure in (Broken(), None):
            webview2.CoreWebView2.ProcessFailed.set(webview2, failure)
        webview2.CoreWebView2InitializationCompleted.set(webview2, None)
        monkeypatch.setattr(run, "_maximized", planted)
        window.webview2_started()

    shown = WindowShown(True, False)
    done = since_start(lived(monkeypatch, tmp_path, life))
    assert done == [("title bar off", HWND), shown, shown]
    assert [
        (each["where"], each["opens"], each["fault"]["frames"][-1]["function"])
        for each in recorded
    ] == [
        ("window.page_failed", True, "planted"),
        ("window.page_failed", True, "failed"),
        ("window.started", True, "_watch_page"),
        ("window.started", True, "planted"),
    ]
    assert not caplog.records
    assert not [each for each in SECRETS if each in json.dumps(recorded)]
