from pathlib import Path

import pytest

from ritmelli.kernel import Event
from ritmelli.ports.window import run
from ritmelli.ports.window.effects import MaximizeWindow, MinimizeWindow
from ritmelli.ports.window.run_test import Window, lived


def test_only_a_shown_window_goes_down_to_the_taskbar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[Event] = []

    def life(window: Window) -> None:
        run.minimize_window(MinimizeWindow(), events.append)
        window.events.shown.set()
        run.minimize_window(MinimizeWindow(), events.append)
        window.events.closed.set()
        run.minimize_window(MinimizeWindow(), events.append)

    assert lived(monkeypatch, tmp_path, life)[2:] == ["minimize"]


def test_on_maximizes_the_window_and_off_restores_it_from_either_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[Event] = []

    def life(window: Window) -> None:
        window.events.shown.set()
        for on in (True, True, False, False, True):
            run.maximize_window(MaximizeWindow(on), events.append)

    assert lived(monkeypatch, tmp_path, life)[2:] == [
        "maximize",
        "maximize",
        "restore",
        "restore",
        "maximize",
    ]
