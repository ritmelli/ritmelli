from dataclasses import dataclass
from typing import Literal

from ritmelli.kernel import Event, Message, Role, shown, slice_, unseen


@dataclass(frozen=True)
class Tempo:
    start: float | None
    end: float | None


@dataclass(frozen=True)
class Record:
    id: str
    title: str
    duration: float | None
    youtube_id: str | None
    thumb: str | None
    channel: str | None
    added: str
    last_position: float = 0.0
    plays: int = 0
    quick: bool = False
    lufs: float | None = None
    album_title: str | None = None
    album_artist: str | None = None
    video_thumb: str | None = None
    cover_looked_up: bool = False
    tempo: Tempo | None = None
    short_title: str | None = None
    played_at: str | None = None
    icon: str | None = None
    from_youtube: bool = False
    source_title: str | None = None
    link: str | None = None


@dataclass(frozen=True)
class Download:
    """kind is "download" for a track that plays or is queued, "save" for one a person
    asked to save, and "endless" once that save records a source with no known end."""

    id: str
    kind: str
    label: str
    status: Literal["running", "done", "error"]
    progress: float
    error: Message | None
    record_id: str | None
    play: bool
    started: float
    finished: float | None = None


@dataclass(frozen=True)
class VideoLoudness:
    ref: str
    lufs: float


@dataclass(frozen=True)
class Removed:
    record: Record
    before: tuple[str, ...]


@slice_
@dataclass(frozen=True)
class LibraryState:
    shelf: tuple[Record, ...] = shown((), to={Role.PHONE})
    downloads: tuple[Download, ...] = shown((), to={Role.PHONE})
    unread: tuple[str, ...] = shown((), to={Role.PHONE})
    unsaved: tuple[str, ...] = shown((), to={Role.PHONE})
    listen_ref: str | None = None
    listen_from: float = 0.0
    listen_left: float = 0.0
    analyzed: tuple[str, ...] = unseen(())
    analyzing: str | None = None
    loudness: tuple[VideoLoudness, ...] = unseen(())
    youtube_down: bool = shown(False, to={Role.PHONE})
    channels_asked: tuple[str, ...] = unseen(())
    removed: tuple[Removed, ...] = unseen(())


@dataclass(frozen=True)
class DownloadAsked(Event, feature="library"):
    ref: str
    label: str
    save: bool = False


@dataclass(frozen=True)
class DownloadsLeft(Event, feature="library"):
    downloads: tuple[DownloadAsked, ...]
    counted: bool


@dataclass(frozen=True)
class DeckHeard(Event, feature="library"):
    ref: str
    seconds: float
    playing: bool


@dataclass(frozen=True)
class DeckSettled(Event, feature="library"): ...


@dataclass(frozen=True)
class CoversDue(Event, feature="library"): ...


@dataclass(frozen=True)
class AnalysisAsked(Event, feature="library"):
    record: Record
