"""What a feature asks of a music source. The executors live in the module named for the
mode: mock.py answers from memory in --mock, and run.py, in the real mode, will ask the
child process that runs the code of the source. A ref is `<source>:<target>`:
`youtube:<11-character id>` or `youtube:<http(s) link>`, and `mock:<name>` in --mock.
A record of the shelf never comes here: storage finds its file. A download to the
library names the file of a YouTube video by its id and YOUTUBE_MARK, and storage knows
by that name the file of a deleted song that is asked for again."""

from dataclasses import dataclass

from ritmelli.kernel import Effect, Event

YOUTUBE_MARK = ".youtube"


@dataclass(frozen=True)
class PrepareAudio(Effect):
    ref: str
    on_air: str


@dataclass(frozen=True)
class Resolve(Effect):
    ref: str
    attempt: int = 1
    until: float | None = None
    similar: bool = False
    on_air: str | None = None
    stream_error: str | None = None


@dataclass(frozen=True)
class Resolved(Event):
    of: Resolve
    stream: str
    id: str | None = None
    duration: float | None = None
    title: str | None = None
    channel: str | None = None
    thumb: str | None = None


@dataclass(frozen=True)
class ResolveFailed(Event):
    of: Resolve
    reason: str
    again: Resolve | None = None


@dataclass(frozen=True)
class FindChannel(Effect):
    ref: str


@dataclass(frozen=True)
class ChannelFound(Event):
    of: FindChannel
    channel: str | None


@dataclass(frozen=True)
class SearchTracks(Effect):
    text: str
    count: int
    start: int
    tag: str = ""


@dataclass(frozen=True)
class Hit:
    ref: str
    title: str
    duration: float | None
    channel: str | None
    thumb: str | None


@dataclass(frozen=True)
class TracksFound(Event):
    of: SearchTracks
    hits: tuple[Hit, ...]


@dataclass(frozen=True)
class SearchFailed(Event):
    of: SearchTracks
    reason: str
    case: str = ""


@dataclass(frozen=True)
class FindSongs(Effect):
    text: str
    count: int
    tag: str = ""


@dataclass(frozen=True)
class SongsFound(Event):
    of: FindSongs
    hits: tuple[Hit, ...]


@dataclass(frozen=True)
class SongsFailed(Event):
    of: FindSongs
    reason: str


@dataclass(frozen=True)
class FindSimilar(Effect):
    ref: str
    count: int
    shortest: float
    longest: float


@dataclass(frozen=True)
class Similar:
    hit: Hit
    kind: str | None


@dataclass(frozen=True)
class SimilarFound(Event):
    of: FindSimilar
    tracks: tuple[Similar, ...]


@dataclass(frozen=True)
class SimilarFailed(Event):
    of: FindSimilar
    reason: str


@dataclass(frozen=True)
class FindAlbumTrack(Effect):
    hit: Hit
    kind: str | None
    tag: str = ""


@dataclass(frozen=True)
class AlbumTrack:
    ref: str
    title: str
    artist: str | None
    cover: str | None
    duration: float | None


@dataclass(frozen=True)
class AlbumTrackFound(Event):
    of: FindAlbumTrack
    track: AlbumTrack | None


@dataclass(frozen=True)
class AlbumTrackFailed(Event):
    of: FindAlbumTrack
    reason: str


@dataclass(frozen=True)
class AlbumTrackSkipped(Event):
    of: FindAlbumTrack


@dataclass(frozen=True)
class DownloadAudio(Effect):
    """Only endless records a source with no known end: without it, DownloadSkipped."""

    job: str
    ref: str
    endless: bool = False


@dataclass(frozen=True)
class DownloadProgressed(Event, feature="library"):
    job: str
    progress: float


@dataclass(frozen=True)
class Downloaded(Event):
    of: DownloadAudio
    file: str
    hit: Hit
    added: str


@dataclass(frozen=True)
class DownloadFailed(Event):
    of: DownloadAudio
    reason: str


@dataclass(frozen=True)
class DownloadSkipped(Event):
    of: DownloadAudio


@dataclass(frozen=True)
class WarmSources(Effect): ...
