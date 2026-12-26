from dataclasses import replace

from ritmelli.features.session.state import SessionState
from ritmelli.kernel import Message, Outcome, Result, State


def answered(
    state: State, place: str | None, by: str | None, error: Message | None, /
) -> Outcome[Result]:
    session = state[SessionState]
    if session.offer is None:
        return Outcome(state)
    offer = replace(session.offer, place=place, by=by, error=error)
    return Outcome(state.put(replace(session, offer=offer)))
