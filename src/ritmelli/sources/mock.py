import re

from ritmelli.kernel import Emit, runs
from ritmelli.sources.effects import (
    AlbumTrack,
    AlbumTrackFailed,
    AlbumTrackFound,
    DownloadAudio,
    Downloaded,
    DownloadFailed,
    DownloadProgressed,
    DownloadSkipped,
    FindAlbumTrack,
    FindChannel,
    FindSimilar,
    FindSongs,
    Hit,
    PrepareAudio,
    Resolve,
    Resolved,
    ResolveFailed,
    SearchFailed,
    SearchTracks,
    Similar,
    SimilarFailed,
    SimilarFound,
    SongsFailed,
    SongsFound,
    TracksFound,
    WarmSources,
)

DURATION = 180.0
LINK = re.compile(r"(?:v=|youtu\.be/)(.{11})")


def track(name: str, /) -> Hit:
    return Hit(f"mock:{name}", name.capitalize(), DURATION, "Mock", None)


TRACKS = tuple(map(track, ("one", "two", "three", "four", "five")))


def holding(text: str, /) -> tuple[Hit, ...]:
    folded = text.casefold()
    return tuple(hit for hit in TRACKS if folded in hit.title.casefold())


@runs(Resolve, rail="sources")
def resolve(effect: Resolve, emit: Emit, /) -> None:
    if effect.ref == "mock:refuse":
        emit(ResolveFailed(effect, "mock refused"))
    else:
        emit(Resolved(effect, f"memory:{effect.ref}"))


@runs(PrepareAudio, rail="sources")
def prepare_audio(_effect: PrepareAudio, _emit: Emit, /) -> None: ...


@runs(FindChannel, rail="sources")
def find_channel(_effect: FindChannel, _emit: Emit, /) -> None: ...


@runs(SearchTracks, rail="sources")
def search_tracks(effect: SearchTracks, emit: Emit, /) -> None:
    if effect.text == "mock:fail":
        emit(SearchFailed(effect, "mock failed"))
    elif effect.text == "mock:late":
        emit(SearchFailed(effect, "mock timed out", case="late"))
    elif effect.text == "mock:quit":
        emit(SearchFailed(effect, "mock quit", case="quit"))
    else:
        link = LINK.search(effect.text)
        found = (track(link[1]),) if link else holding(effect.text)
        emit(TracksFound(effect, found[effect.start : effect.start + effect.count]))


@runs(FindSongs, rail="sources")
def find_songs(effect: FindSongs, emit: Emit, /) -> None:
    if effect.text == "mock:fail":
        emit(SongsFailed(effect, "mock failed"))
    else:
        found = TRACKS[:1] if LINK.search(effect.text) else holding(effect.text)
        emit(SongsFound(effect, found[: effect.count]))


@runs(FindSimilar, rail="sources")
def find_similar(effect: FindSimilar, emit: Emit, /) -> None:
    if effect.ref == "mock:refuse":
        emit(SimilarFailed(effect, "mock refused"))
    else:
        fits = effect.shortest <= DURATION <= effect.longest
        others = [
            Similar(hit, "song") for hit in TRACKS if fits and hit.ref != effect.ref
        ]
        emit(SimilarFound(effect, tuple(others[: effect.count])))


@runs(FindAlbumTrack, rail="sources")
def find_album_track(effect: FindAlbumTrack, emit: Emit, /) -> None:
    hit = effect.hit
    if hit.ref == "mock:refuse":
        emit(AlbumTrackFailed(effect, "mock refused"))
    elif hit.ref.startswith("mock:"):
        album = AlbumTrack(hit.ref, hit.title, "Mock", None, DURATION)
        emit(AlbumTrackFound(effect, album))
    else:
        emit(AlbumTrackFound(effect, None))


@runs(DownloadAudio, rail="sources")
def download_audio(effect: DownloadAudio, emit: Emit, /) -> None:
    source, _, name = effect.ref.partition(":")
    if source != "mock":
        emit(DownloadFailed(effect, "mock downloads only mock refs"))
    elif name == "refuse":
        emit(DownloadFailed(effect, "mock refused"))
    elif name == "live-stream":
        if not effect.endless:
            emit(DownloadSkipped(effect))
    else:
        emit(DownloadProgressed(effect.job, 0.5))
        emit(Downloaded(effect, f"{name}.mock", track(name), "2000-01-01T00:00:00"))


@runs(WarmSources, rail="sources")
def warm_sources(_effect: WarmSources, _emit: Emit, /) -> None: ...
