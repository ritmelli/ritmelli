from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import override

import pytest

from ritmelli.diagnostics.calls import Record
from ritmelli.diagnostics.trace import traced
from ritmelli.ports.window.effects import WindowShown
from ritmelli.ports.window.run_test import HWND, Window, lived, since_start

NO_RUNTIME = FileNotFoundError(2, "no runtime")


class TooOld:
    @override
    def __setattr__(self, name: str, value: object) -> None:
        raise NotImplementedError(name)


def failed_to_start(window: Window) -> None:
    window.native.browser.webview.CoreWebView2 = None
    window.events.before_show.set()
    window.webview2_started(NO_RUNTIME)


def too_old_for_the_drag_region(window: Window) -> None:
    page = window.native.browser.webview.CoreWebView2
    page.Settings = TooOld()
    window.events.before_show.set()
    window.webview2_started()
    failure = SimpleNamespace(ProcessFailedKind="RenderProcessExited", ExitCode=1)
    page.ProcessFailed.set(page, failure)


@pytest.mark.parametrize(
    ("life", "told"),
    [
        (
            failed_to_start,
            {"opens": True, "where": "window.started", "fault": traced(NO_RUNTIME)},
        ),
        (too_old_for_the_drag_region, {"kind": "child", "process": "page"}),
    ],
)
def test_a_webview2_with_no_drag_region_gets_the_title_bar_back_and_tells_what_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded: list[Record],
    life: Callable[[Window], None],
    told: Record,
) -> None:
    assert since_start(lived(monkeypatch, tmp_path, life)) == [
        ("title bar off", HWND),
        "title bar back",
        WindowShown(False, False),
    ]
    [record] = recorded
    assert record | told == record
