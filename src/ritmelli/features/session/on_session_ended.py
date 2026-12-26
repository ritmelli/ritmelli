from dataclasses import replace

from ritmelli.audio.effects import DuckMusic
from ritmelli.features.mix.ops.ducked import ducked
from ritmelli.features.session.state import SessionState
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.ports.session.effects import SessionEnded

OFF = 0


@on(SessionEnded)
def session_ended(state: State, event: SessionEnded, /) -> Outcome[Result]:
    session = state[SessionState]
    if session.current is None:
        return Outcome(state)
    place = session.current.place
    match event.reason:
        case "host_ended":
            said = None
        case "crashed" | "off":
            said = message(__name__, "session.ended.failed", name=place)
        case reason:
            said = message(__name__, f"session.ended.{reason}", name=place)
    over = state.put(replace(session, current=None, ended=said))
    return Outcome(ducked(over, OFF, OFF), effects=(DuckMusic(0.0, 0),))
