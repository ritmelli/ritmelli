from ritmelli.audio.effects import ShareRawVoice
from ritmelli.features.session.ops.now import now
from ritmelli.features.session.state import SessionState
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.session.effects import SessionLinked


@on(SessionLinked)
def session_linked(state: State, _event: SessionLinked, /) -> Outcome[Result]:
    linked = now(state, "on")
    current = linked[SessionState].current
    if current is None:
        return Outcome(linked)
    return Outcome(linked, effects=(ShareRawVoice(current.voice),))
