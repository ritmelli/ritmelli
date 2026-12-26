from ritmelli.audio.effects import DuckMusic
from ritmelli.features.mix.ops.ducked import ducked
from ritmelli.features.session.ops.now import now
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.session.effects import SessionLost

OFF = 0


@on(SessionLost)
def session_lost(state: State, _event: SessionLost, /) -> Outcome[Result]:
    lost = ducked(now(state, "lost"), OFF, OFF)
    return Outcome(lost, effects=(DuckMusic(0.0, 0),))
