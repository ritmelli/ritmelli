from ritmelli.features.session.ops.answered import answered
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.ports.invite.effects import InviteRefused


@on(InviteRefused)
def invite_refused(state: State, _event: InviteRefused, /) -> Outcome[Result]:
    return answered(state, None, None, message(__name__, "session.invite_refused"))
