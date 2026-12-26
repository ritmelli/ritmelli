from ritmelli.features.session.ops.answered import answered
from ritmelli.kernel import Outcome, Result, State, on
from ritmelli.ports.invite.effects import InviteFound


@on(InviteFound)
def invite_found(state: State, event: InviteFound, /) -> Outcome[Result]:
    return answered(state, event.place, event.by, None)
