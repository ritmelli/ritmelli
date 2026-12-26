from ritmelli.features.session.ops.now import now
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.session.effects import SessionLinked


@on(SessionLinked)
def session_linked(state: State, _event: SessionLinked, /) -> Outcome[Result]:
    return Outcome(now(state, "on"))
