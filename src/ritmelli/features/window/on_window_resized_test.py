from dataclasses import replace

from ritmelli.features.window.on_window_resized import window_resized
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.window.effects import WindowResized


def test_sets_maximized_from_the_report_and_keeps_the_rest() -> None:
    restored = WindowState(welcome_seen=True, chromeless=True)
    maximized = window_resized(State().put(restored), WindowResized(True))
    assert maximized == Outcome(State().put(replace(restored, maximized=True)))
    assert window_resized(maximized.state, WindowResized(True)) == maximized
    assert window_resized(maximized.state, WindowResized(False)) == Outcome(
        State().put(restored)
    )
