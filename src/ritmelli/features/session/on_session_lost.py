from ritmelli.audio.effects import ShareRawVoice
from ritmelli.features.session.ops.now import now
from ritmelli.features.session.ops.unducked import unducked
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.session.effects import SessionLost


@on(SessionLost)
def session_lost(state: State, _event: SessionLost, /) -> Outcome[Result]:
    return unducked(now(state, "lost"), ShareRawVoice(False))
