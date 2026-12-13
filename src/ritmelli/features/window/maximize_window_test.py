from ritmelli.features.window.maximize_window import MaximizeWindow
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.window import effects as window
from ritmelli.testing import run, sent


def test_the_example_asks_the_window_to_maximize_and_leaves_maximized_to_it() -> None:
    assert run(WindowState(), sent(MaximizeWindow)) == Outcome(
        State().put(WindowState()), effects=(window.MaximizeWindow(True),)
    )


def test_off_asks_the_window_to_restore_and_leaves_maximized_to_it() -> None:
    maximized = WindowState(maximized=True)
    assert run(maximized, MaximizeWindow(on=False)) == Outcome(
        State().put(maximized), effects=(window.MaximizeWindow(False),)
    )
