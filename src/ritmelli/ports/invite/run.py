from ritmelli.kernel import Emit, runs
from ritmelli.ports.invite.effects import FindInvite, InviteUnreached


@runs(FindInvite, rail="general")
def find_invite(effect: FindInvite, emit: Emit, /) -> None:
    """The question to the relay comes later. Until then, each invite is unreached."""
    emit(InviteUnreached(effect))
