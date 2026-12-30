from dataclasses import dataclass
from typing import Literal

from ritmelli.kernel import Message, Role, shown, slice_, unseen

Status = Literal["connecting", "on", "lost"]


@dataclass(frozen=True)
class Offer:
    invite: str
    place: str | None = None
    by: str | None = None
    error: Message | None = None
    lookup_id: int = 0


@dataclass(frozen=True)
class Current:
    place: str
    status: Status
    voice: bool
    voice_blocked: Message | None = None


@slice_
@dataclass(frozen=True)
class SessionState:
    ready: bool = False
    voice_ready: bool = False
    offer: Offer | None = None
    current: Current | None = shown(None, to={Role.PHONE})
    ended: Message | None = None
    next_lookup_id: int = unseen(1)
