from dataclasses import dataclass, field
from typing import Literal

from ritmelli.kernel import Effect, Event

EndReason = Literal[
    "host_ended",
    "host_left",
    "call_ended",
    "replaced",
    "expired",
    "refused",
    "stopped",
    "limit",
    "idle",
    "restart",
    "failed",
    "outdated",
    "unreachable",
    "lost",
    "off",
    "crashed",
]


@dataclass(frozen=True)
class OpenSession(Effect):
    invite: str = field(repr=False)
    voice: bool


@dataclass(frozen=True)
class CloseSession(Effect):
    pass


@dataclass(frozen=True)
class SetSessionVoice(Effect):
    on: bool


@dataclass(frozen=True)
class SessionLinked(Event, feature="session"):
    """The session is on. It comes again when a lost session is back."""

    of: OpenSession


@dataclass(frozen=True)
class SessionLost(Event, feature="session"):
    of: OpenSession


@dataclass(frozen=True)
class SessionVoiceChanged(Event, feature="session"):
    """`blocked` says why the voice does not go to the session now. None: it goes."""

    of: OpenSession
    blocked: str | None


@dataclass(frozen=True)
class SessionEnded(Event, feature="session"):
    """The session is over and does not come back."""

    of: OpenSession
    reason: EndReason
