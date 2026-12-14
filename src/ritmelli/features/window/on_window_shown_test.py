from dataclasses import replace

from ritmelli.features.window.on_window_shown import window_shown
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.window.effects import WindowShown


def test_sets_chromeless_and_maximized_from_the_report_and_keeps_the_rest() -> None:
    before = WindowState(welcome_seen=True, closing=True)
    shown = window_shown(State().put(before), WindowShown(True, False))
    assert shown == Outcome(State().put(replace(before, chromeless=True)))
    assert window_shown(shown.state, WindowShown(False, True)) == Outcome(
        State().put(replace(before, maximized=True))
    )
