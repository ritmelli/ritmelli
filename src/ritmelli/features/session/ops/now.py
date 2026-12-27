from dataclasses import replace

from ritmelli.features.session.state import SessionState, Status
from ritmelli.kernel import State


def now(state: State, status: Status, /) -> State:
    session = state[SessionState]
    if session.current is None:
        return state
    current = replace(session.current, status=status)
    return state.put(replace(session, current=current))
