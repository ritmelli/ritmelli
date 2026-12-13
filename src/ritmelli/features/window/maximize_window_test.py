from ritmelli.features.window.maximize_window import MaximizeWindow
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.window import effects as window
from ritmelli.testing import run, sent


def test_the_example_from_maximized_asks_to_maximize_and_not_to_restore() -> None:
    maximized = WindowState(maximized=True)
    assert run(maximized, sent(MaximizeWindow)) == Outcome(
        State().put(maximized), effects=(window.MaximizeWindow(True),)
    )


def test_off_asks_the_window_to_restore_and_leaves_maximized_to_it() -> None:
    maximized = WindowState(maximized=True)
    assert run(maximized, MaximizeWindow(on=False)) == Outcome(
        State().put(maximized), effects=(window.MaximizeWindow(False),)
    )
