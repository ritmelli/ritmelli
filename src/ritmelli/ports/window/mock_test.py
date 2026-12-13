from ritmelli.kernel import Event
from ritmelli.ports.window.effects import (
    CloseWindow,
    MaximizeWindow,
    MinimizeWindow,
    RaiseWindow,
    WindowRaised,
    WindowResized,
)
from ritmelli.ports.window.mock import (
    close_window,
    closes,
    maximize_window,
    minimize_window,
    minimizes,
    raise_window,
)


def test_the_mock_raises_the_window_and_keeps_each_close() -> None:
    raised, closing = RaiseWindow(), CloseWindow()
    events: list[Event] = []
    raise_window(raised, events.append)
    close_window(closing, events.append)
    assert events == [WindowRaised(raised)]
    assert closes[-1] is closing


def test_the_mock_keeps_each_minimize_and_answers_a_maximize_with_its_state() -> None:
    minimizing = MinimizeWindow()
    events: list[Event] = []
    minimize_window(minimizing, events.append)
    for on in (True, True, False, False, True):
        maximize_window(MaximizeWindow(on), events.append)
    assert events == [WindowResized(on) for on in (True, True, False, False, True)]
    assert minimizes[-1] is minimizing
