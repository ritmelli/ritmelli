from ritmelli.features.window.minimize_window import MinimizeWindow
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.window import effects as window
from ritmelli.testing import run, sent


def test_the_window_goes_down_to_the_taskbar_and_stays_maximized_in_the_state() -> None:
    maximized = WindowState(chromeless=True, maximized=True)
    assert run(maximized, sent(MinimizeWindow)) == Outcome(
        State().put(maximized), effects=(window.MinimizeWindow(),)
    )
