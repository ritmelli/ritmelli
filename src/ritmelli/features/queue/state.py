from dataclasses import dataclass

from ritmelli.features.library.state import Tempo
from ritmelli.features.playback.state import Anchor, Track
from ritmelli.kernel import Event, Role, shown, slice_, unseen
from ritmelli.sources.effects import Resolve


@dataclass(frozen=True)
class Entry:
    qid: str
    ref: str
    title: str
    duration: float | None = None
    channel: str | None = None
    thumb: str | None = None
    job: str | None = None
    album_title: str | None = None
    album_artist: str | None = None
    similar: bool = False
    kind: str | None = None
    pinned: bool = False
    tempo: Tempo | None = None
    video: str | None = None
    seed_title: str | None = None
    from_youtube: bool = False


@dataclass(frozen=True)
class Waiting:
    track: Track
    seconds: float
    tries: int = 0
    entry: Entry | None = None


@slice_
@dataclass(frozen=True)
class QueueState:
    items: tuple[Entry, ...] = shown((), to={Role.PHONE, Role.REMOTE})
    history: tuple[Track, ...] = shown((), to={Role.PHONE})
    shuffle: bool = shown(False, to={Role.PHONE})
    built_order: tuple[str, ...] = ()
    played: tuple[str, ...] = unseen(())
    stopped_empty: bool = False
    next_qid: int = 0
    seed: int = 0
    retrying: str | None = None
    retries: int = 0
    waiting: Waiting | None = None


@dataclass(frozen=True)
class DeckAsked(Event, feature="queue"):
    track: Track
    start: float
    repeat: bool
    paused: bool = False
    replacing: Anchor | None = None
    of: Resolve | None = None


@dataclass(frozen=True)
class SkipExpired(Event):
    of: Resolve


@dataclass(frozen=True)
class StreamAsked(Event, feature="queue"): ...


@dataclass(frozen=True)
class ChannelWanted(Event, feature="queue"): ...


@dataclass(frozen=True)
class DownloadLost(Event, feature="queue"):
    ref: str
    reason: str


@dataclass(frozen=True)
class SimilarOrderedAfterEnd(Event, feature="queue"): ...
