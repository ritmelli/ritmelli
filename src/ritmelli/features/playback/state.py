from dataclasses import dataclass
from typing import Literal

from ritmelli.features.library.state import Tempo
from ritmelli.kernel import Event, Message, Role, shown, slice_, unseen
from ritmelli.sources.effects import Resolve


@dataclass(frozen=True)
class Track:
    ref: str
    title: str
    duration: float | None = None
    channel: str | None = None
    thumb: str | None = None
    tempo: Tempo | None = None
    video: str | None = None
    similar: bool = False
    seed_title: str | None = None
    from_youtube: bool = False


@dataclass(frozen=True)
class Anchor:
    frame: int
    seconds: float


@dataclass(frozen=True)
class QuickSound:
    ref: str
    title: str
    play: int


@slice_
@dataclass(frozen=True)
class PlaybackState:
    track: Track | None = shown(None, to={Role.PHONE, Role.REMOTE})
    status: Literal["idle", "loading", "playing", "paused", "ended"] = shown(
        "idle", to={Role.PHONE, Role.REMOTE}
    )
    error: Message | None = shown(None, to={Role.PHONE})
    repeat: bool = shown(False, to={Role.PHONE})
    anchor: Anchor | None = shown(None, to={Role.PHONE, Role.REMOTE})
    on_top: tuple[QuickSound, ...] = shown((), to={Role.PHONE})
    gain_db: float | None = shown(None, to={Role.PHONE})
    starting: bool = False
    load_sent: bool = False
    backup: tuple[Resolve, ...] = unseen(())
    next_play: int = 0


@dataclass(frozen=True)
class SwapAsked(Event, feature="playback"):
    record: str
