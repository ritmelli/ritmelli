from dataclasses import replace

from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.window.effects import WindowResized


@on(WindowResized)
def window_resized(state: State, event: WindowResized, /) -> Outcome[Result]:
    return Outcome(state.put(replace(state[WindowState], maximized=event.maximized)))
