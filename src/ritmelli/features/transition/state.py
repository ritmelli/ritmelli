from dataclasses import dataclass
from typing import Literal

from ritmelli.audio.effects import Plan
from ritmelli.features.queue.state import Entry
from ritmelli.kernel import Event, Role, shown, slice_
from ritmelli.sources.effects import Resolve, ResolveFailed


@dataclass(frozen=True)
class Armed:
    entry: Entry
    plan: Plan


@dataclass(frozen=True)
class PassedOver:
    song: str
    count: int


@slice_
@dataclass(frozen=True)
class TransitionState:
    coming: Plan | None = shown(None, to={Role.PHONE})
    done: Plan | None = shown(None, to={Role.PHONE})
    stage: Literal[
        "idle", "waiting", "due", "finding", "planning", "armed", "overlap"
    ] = shown("idle", to={Role.PHONE})
    qid: str | None = shown(None, to={Role.PHONE})
    armed: Armed | None = None
    burst: Literal["asked", "changed"] | None = None
    passed: PassedOver | None = None


@dataclass(frozen=True)
class DeckChanged(Event, feature="transition"):
    moved: bool


@dataclass(frozen=True)
class NextChanged(Event, feature="transition"):
    of: Resolve | None = None
    retry: ResolveFailed | None = None
