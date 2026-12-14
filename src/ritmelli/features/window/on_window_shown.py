from dataclasses import replace

from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.window.effects import WindowShown


@on(WindowShown)
def window_shown(state: State, event: WindowShown, /) -> Outcome[Result]:
    window = state[WindowState]
    shown = replace(window, chromeless=event.chromeless, maximized=event.maximized)
    return Outcome(state.put(shown))
