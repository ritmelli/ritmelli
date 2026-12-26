from ritmelli.kernel import Emit, runs
from ritmelli.ports.invite.effects import (
    FindInvite,
    InviteFound,
    InviteRefused,
    InviteUnreached,
)


@runs(FindInvite, rail="general")
def find_invite(effect: FindInvite, emit: Emit, /) -> None:
    match effect.invite.partition("-")[0]:
        case "expired":
            emit(InviteRefused(effect))
        case "offline":
            emit(InviteUnreached(effect))
        case _:
            emit(InviteFound(effect, "Saturday crew / General", "Ana"))
