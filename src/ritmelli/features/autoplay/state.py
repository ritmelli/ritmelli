from dataclasses import dataclass

from ritmelli.features.library.state import Tempo
from ritmelli.kernel import Effect, Event, Role, shown, slice_, unseen
from ritmelli.sources.effects import AlbumTrack, Similar


@dataclass(frozen=True)
class VideoTempo:
    ref: str
    tempo: Tempo | None


@dataclass(frozen=True)
class VideoAlbumTrack:
    ref: str
    track: AlbumTrack | None


@slice_
@dataclass(frozen=True)
class AutoplayState:
    on: bool = shown(True, to={Role.PHONE})
    refused: tuple[str, ...] = ()
    left_out_songs: tuple[str, ...] = unseen(())
    found: tuple[Similar, ...] = unseen(())
    found_of: str | None = None
    last_similar: str | None = None
    asking_similar: bool = False
    analyzed: tuple[VideoTempo, ...] = unseen(())
    analyzing: str | None = None
    analyzing_duration: float | None = None
    looked_up: tuple[VideoAlbumTrack, ...] = unseen(())
    looking_up: tuple[str, ...] = unseen(())
    failed_lookups: tuple[Similar, ...] = ()
    settled: bool = False
    counted: str | None = None
    seed_title: str | None = None


@dataclass(frozen=True)
class SimilarAsked(Event, feature="autoplay"):
    new_track: bool = False
    track: str | None = None
    video: str | None = None


@dataclass(frozen=True)
class TempoAsked(Event, feature="autoplay"): ...


@dataclass(frozen=True)
class AlbumTracksAsked(Event, feature="autoplay"):
    lookups: tuple[Effect, ...]
