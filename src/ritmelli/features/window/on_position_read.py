from ritmelli.audio.effects import PositionRead
from ritmelli.features.library.ops.stopped_at import stopped_at
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.window.effects import CloseWindow


@on(PositionRead)
def position_read(state: State, event: PositionRead, /) -> Outcome[Result]:
    state, save = stopped_at(state, event.of.tag, event.seconds)
    state, silence = stopped(state)
    return Outcome(state, effects=(*save, *silence, CloseWindow()))
