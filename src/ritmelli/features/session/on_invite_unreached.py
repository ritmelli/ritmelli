from ritmelli.features.session.ops.answered import answered
from ritmelli.kernel import Outcome, Result, State, message, on
from ritmelli.ports.invite.effects import InviteUnreached


@on(InviteUnreached)
def invite_unreached(state: State, _event: InviteUnreached, /) -> Outcome[Result]:
    return answered(state, None, None, message(__name__, "session.invite_unreached"))
