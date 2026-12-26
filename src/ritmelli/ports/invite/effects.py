from dataclasses import dataclass, field

from ritmelli.kernel import Effect, Event


@dataclass(frozen=True)
class FindInvite(Effect):
    """Ask the relay for the place of an invite. Asking does not use it up."""

    invite: str = field(repr=False)


@dataclass(frozen=True)
class InviteFound(Event):
    """`by` is the name of the person who made the invite."""

    of: FindInvite
    place: str
    by: str


@dataclass(frozen=True)
class InviteRefused(Event):
    """The invite was used, has expired or never existed."""

    of: FindInvite


@dataclass(frozen=True)
class InviteUnreached(Event):
    """The relay did not answer, or not with a place."""

    of: FindInvite
