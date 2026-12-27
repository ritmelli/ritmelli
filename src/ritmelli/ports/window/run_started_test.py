from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import override

import pytest

from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.trace import traced
from ritmelli.ports.window.effects import WindowShown
from ritmelli.ports.window.run_ended_test import Kind, fail
from ritmelli.ports.window.run_test import (
    HWND,
    Window,
    expect_bounds,
    lived,
    since_start,
)


class COMError(Exception):
    HResult = property(lambda self: self.args[0])


NO_ACCESS = COMError(-0x7FFF0001)
NULL_POINTER = COMError(-0x7FFFBFFD)
ABORTED = COMError(-0x7FFFBFFC)
FAILED = {"opens": True, "where": "window.started", "fault": traced(NO_ACCESS)}


class TooOld:
    @override
    def __setattr__(self, name: str, value: object) -> None:
        raise NotImplementedError(name)


def failed_to_start(error: Exception, window: Window, /) -> None:
    window.native.browser.webview.CoreWebView2 = None
    window.events.before_show.set()
    window.webview2_started(error)


def failed_before_the_window_was_made(window: Window) -> None:
    window.native.browser.webview.CoreWebView2 = None
    window.failed_at_once = NO_ACCESS
    expect_bounds((547, 54, 3002, 1636), maximized=True)(window)


def too_old_for_the_drag_region(window: Window) -> None:
    page = window.native.browser.webview.CoreWebView2
    page.Settings = TooOld()
    window.events.before_show.set()
    window.webview2_started()
    fail(window, Kind.RenderProcessExited, 1)


@pytest.mark.parametrize(
    ("life", "told"),
    [
        (partial(failed_to_start, NO_ACCESS), [FAILED]),
        (partial(failed_to_start, NULL_POINTER), [FAILED]),
        (partial(failed_to_start, ABORTED), []),
        (failed_before_the_window_was_made, [FAILED]),
        (too_old_for_the_drag_region, [{"kind": "child", "process": "page"}]),
    ],
)
def test_a_webview2_with_no_drag_region_gets_the_title_bar_back_and_tells_what_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded: list[Record],
    life: Callable[[Window], None],
    told: list[Record],
) -> None:
    done = lived(monkeypatch, tmp_path, life, work=(0, 0, 4096, 1728), dpi=216)
    assert since_start(done) == [
        ("title bar off", HWND),
        "title bar back",
        WindowShown(False, True),
    ]
    assert [a | b for a, b in zip(recorded, told, strict=True)] == recorded
