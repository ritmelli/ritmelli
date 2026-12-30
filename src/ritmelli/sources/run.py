import math
import sys
import threading
import weakref
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from threading import Timer
from typing import Any, LiteralString

from ritmelli import diagnostics
from ritmelli.features.autoplay.ops.ask_album_tracks import wanted_lookups
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.stream_failed import saves_the_deck
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops.upcoming import upcoming
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Constant, Emit, Event, State, runs
from ritmelli.kernel.keeper import Keeper
from ritmelli.sources import children, standby
from ritmelli.sources.children import SourceFailed, SourceLate, SourceQuit
from ritmelli.sources.effects import (
    AlbumTrack,
    AlbumTrackFailed,
    AlbumTrackFound,
    AlbumTrackSkipped,
    ChannelFound,
    DownloadAudio,
    Downloaded,
    DownloadFailed,
    DownloadProgressed,
    FindAlbumTrack,
    FindChannel,
    FindSimilar,
    FindSongs,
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

RESOLVE_TIMEOUT = Constant(
    15, "s", why="A skip waits 20 s, and shows why it failed only if this ends first."
)
RESOLVE_TRIES = Constant(
    3, "tries", why="As many as v0.7.0 made for a stream whose process failed."
)
RESOLVE_PAUSE = Constant(1, "s", why="v0.7.0 waited this long before the next try.")
SEARCH_TIMEOUT = Constant(
    25, "s", why="A search waits 30 s, and shows why it failed only if this ends first."
)
SONGS_TIMEOUT = Constant(
    4, "s", why="A request of the remote caller falls back to the search after it."
)
FIND_TIMEOUT = Constant(
    30, "s", why="Nobody waits on similar tracks or an album track: they come later."
)
CHANNEL_TIMEOUT = Constant(
    10, "s", why="The channel only shows on the screen: nobody waits on it."
)
OPS = {"album": "album_track"}


class NoStandby(SourceFailed): ...


def _tell(request: LiteralString, *errors: Exception, **numbers: float) -> None:
    for error in dict.fromkeys(errors):
        match error:
            case children.NotRequested():
                continue
            case NoStandby():
                how = "no_standby"
            case SourceFailed() | SourceQuit():
                how = children.how(error)
            case OSError():
                how = "quit" if hasattr(error, "__notes__") else "not_started"
            case _:
                place = "resolve" if "attempt" in numbers else OPS.get(request, request)
                diagnostics.fault(error, place)
                continue
        diagnostics.reason(f"source.{request}_{how}", **numbers)


@runs(PrepareAudio, rail="sources")
def prepare_audio(effect: PrepareAudio, emit: Emit, /) -> None:
    owner = getattr(emit, "__self__", None)
    if isinstance(owner, Keeper):
        standby.prepare(effect, lambda: effect in upcoming(owner.snapshot().state))


def _on_deck(effect: Resolve, state: State) -> bool:
    track = state[PlaybackState].track
    return track is not None and ref_by_video(track.ref, track.video) == effect.ref


def _unsaved(effect: Resolve, emit: Emit) -> bool:
    owner = getattr(emit, "__self__", None)
    if not isinstance(owner, Keeper):
        return True
    state = owner.snapshot().state
    return _on_deck(effect, state) and not saves_the_deck(state)


def _wanted(effect: Resolve, emit: Emit, why: str = "no longer requested") -> None:
    owner = getattr(emit, "__self__", None)
    chosen = not effect.similar and effect.stream_error is None
    if chosen or not isinstance(owner, Keeper):
        return
    state = owner.snapshot().state
    if effect.lane == "transition.next":
        items = state[QueueState].items
        finding = state[TransitionState].stage == "finding"
        if finding and items and items[0].ref == effect.ref:
            return
    elif _on_deck(effect, state):
        return
    raise children.NotRequested(why)


def _retrying(effect: Resolve, emit: Emit) -> bool:
    owner = getattr(emit, "__self__", None)
    return (
        effect.similar
        and effect.lane == "deck.load"
        and isinstance(owner, Keeper)
        and owner.snapshot().state[QueueState].retrying == effect.ref
    )


def _stream(
    effect: Resolve, name: str, target: str, refused: list[Exception], end: float
) -> Resolved:
    request = {"op": "resolve", "target": target}
    left = max(1, math.ceil(end - children.clock()))
    try:
        return Resolved(effect, **children.ask(name, request, left))
    except Exception as error:
        refused.append(error)
        raise


@runs(Resolve, rail="sources")
def resolve(effect: Resolve, emit: Emit, /) -> None:
    end = effect.until
    if end is None:
        end = children.clock() + RESOLVE_TIMEOUT
    plays = {"recommended": effect.similar}
    request = "stream" if effect.lane == "deck.load" else "analysis"
    request = "next" if effect.lane == "transition.next" else request
    numbers = {"attempt": effect.attempt, **({} if request == "analysis" else plays)}
    refused: list[Exception] = []
    try:
        name, target = children.split(effect.ref)
        ask = partial(_stream, effect, name, target, refused)
        prepared = None
        recommended = effect.similar and effect.attempt == 1
        if name == "youtube" and (recommended or effect.stream_error is not None):
            _wanted(effect, emit)
            stream = None
            if effect.lane == "deck.load":
                stream = partial(ask, end - standby.WAIT)
            wanted = partial(_wanted, effect, emit)
            prepared = standby.audio(
                effect,
                target,
                wanted,
                stream,
                retrying=_retrying(effect, emit),
                unsaved=None if effect.similar else partial(_unsaved, effect, emit),
            )
            if prepared is None and effect.stream_error is not None:
                wanted(effect.stream_error)
                raise NoStandby(effect.stream_error)
            if effect.lane == "transition.next":
                end = children.clock() + RESOLVE_TIMEOUT
        if prepared is None:
            _wanted(effect, emit)
            prepared = ask(end)
    except Exception as error:
        _tell(request, *refused, error, **numbers)
        tried = f"attempt {effect.attempt} of {int(RESOLVE_TRIES)}"
        print(f"stream: {tried} failed for {effect.ref}: {error}", file=sys.stderr)
        late = end - children.clock() <= RESOLVE_PAUSE
        if isinstance(error, SourceFailed) or effect.attempt == RESOLVE_TRIES or late:
            emit(ResolveFailed(effect, str(error)))
            return
        again = replace(effect, attempt=effect.attempt + 1, until=end)
        Timer(RESOLVE_PAUSE, emit, (ResolveFailed(effect, str(error), again),)).start()
    else:
        _tell(request, *refused, **numbers, recovered=True)
        emit(prepared)


@runs(FindChannel, rail="sources")
def find_channel(effect: FindChannel, emit: Emit, /) -> None:
    threading.Thread(target=_ask_channel, args=(effect, emit), daemon=True).start()


def _ask_channel(effect: FindChannel, emit: Emit) -> None:
    try:
        name, target = children.split(effect.ref)
        request = {"op": "channel", "target": target}
        found = children.ask_reserve(name, request, CHANNEL_TIMEOUT)
    except Exception as error:
        _tell("channel", error)
        print(f"channel: couldn't look up {effect.ref}: {error}", file=sys.stderr)
    else:
        emit(ChannelFound(effect, found))


@runs(SearchTracks, rail="sources")
def search_tracks(effect: SearchTracks, emit: Emit, /) -> None:
    asked = {
        "op": "search",
        "text": effect.text,
        "count": effect.count,
        "start": effect.start,
    }
    try:
        found = children.ask("youtube", asked, SEARCH_TIMEOUT)
    except Exception as error:
        _tell("search", error)
        cases: dict[type[Exception], str] = {SourceLate: "late", SourceQuit: "quit"}
        emit(SearchFailed(effect, str(error), case=cases.get(type(error), "")))
    else:
        emit(TracksFound(effect, tuple(map(children.hit, found))))


@runs(WarmSources, rail="sources")
def warm_sources(_effect: WarmSources, _emit: Emit, /) -> None:
    children.warm("youtube")


downloads: Path | None = None


def download_into(folder: Path) -> None:
    global downloads
    downloads = folder


@runs(FindSongs, rail="sources")
def find_songs(effect: FindSongs, emit: Emit, /) -> None:
    request = {"op": "songs", "text": effect.text, "count": effect.count}
    try:
        found = children.ask("youtube", request, SONGS_TIMEOUT)
    except Exception as error:
        _tell("songs", error)
        emit(SongsFailed(effect, str(error)))
    else:
        emit(SongsFound(effect, tuple(map(children.hit, found))))


def _once(
    asked: LiteralString,
    ref: str,
    request: Callable[[str], Mapping[str, Any]],
    timeout: float | None,
    progress: Callable[[float], None],
    emit: Emit,
    failed: Callable[[str], Event],
    found: Callable[[Any], Event],
    gate: Callable[[Callable[[], None]], None] | None = None,
) -> None:
    def missed(error: Exception) -> None:
        _tell(asked, error)
        emit(failed(str(error)))

    def ended(outcome: Any) -> None:
        missed(outcome) if isinstance(outcome, SourceFailed) else emit(found(outcome))

    try:
        name, target = children.split(ref)
        launch = partial(children.once, name, request(target), timeout, progress, ended)
        launch() if gate is None else gate(launch)
    except Exception as error:
        missed(error)


@runs(FindSimilar, rail="sources")
def find_similar(effect: FindSimilar, emit: Emit, /) -> None:
    def found(tracks: list[Mapping[str, Any]]) -> Event:
        similar = (Similar(children.hit(each["hit"]), each["kind"]) for each in tracks)
        return SimilarFound(effect, tuple(similar))

    def request(target: str) -> Mapping[str, Any]:
        return {
            "op": "similar",
            "target": target,
            "count": effect.count,
            "shortest": effect.shortest,
            "longest": effect.longest,
        }

    def failed(reason: str) -> Event:
        print(
            f"auto: couldn't find similar tracks for {effect.ref!r}: {reason}",
            file=sys.stderr,
        )
        return SimilarFailed(effect, reason)

    ref = effect.ref
    _once("similar", ref, request, FIND_TIMEOUT, lambda _: None, emit, failed, found)


def _answered(cover: bool, track: AlbumTrack | None) -> str:
    if track is None:
        return "keeping the video one" if cover else "only the video"
    if cover:
        return f"the album one ({track.artist} - {track.title})"
    return f"the audio version {track.ref.partition(':')[2]} ({track.duration} s)"


_launch_lock = threading.Lock()
_watched: weakref.WeakSet[Keeper] = weakref.WeakSet()


def _sync(_snapshot: object) -> None:
    with _launch_lock:
        pass


@runs(FindAlbumTrack, rail="sources")
def find_album_track(effect: FindAlbumTrack, emit: Emit, /) -> None:
    ref, title, cover = effect.hit.ref, effect.hit.title, effect.tag == "cover"
    owner = None if cover else getattr(emit, "__self__", None)
    prefix = "cover" if cover else "audio"

    def found(answer: Mapping[str, Any] | None) -> Event:
        track = None if answer is None else AlbumTrack(**answer)
        print(f"{prefix}: {title!r}: {_answered(cover, track)}", file=sys.stderr)
        return AlbumTrackFound(effect, track)

    def failed(reason: str) -> Event:
        print(f"{prefix}: couldn't look up {title!r}: {reason}", file=sys.stderr)
        return AlbumTrackFailed(effect, reason)

    def request(_target: str) -> Mapping[str, Any]:
        return {"op": "album_track", "hit": asdict(effect.hit), "kind": effect.kind}

    def gate(launch: Callable[[], None]) -> None:
        if not isinstance(owner, Keeper):
            launch()
            return
        with _launch_lock:
            if owner not in _watched:
                _watched.add(owner)
                owner.subscribe(_sync)
            if ref in wanted_lookups(owner.snapshot().state):
                launch()
                return
        emit(AlbumTrackSkipped(effect))

    _once(
        "album", ref, request, FIND_TIMEOUT, lambda _: None, emit, failed, found, gate
    )


@runs(DownloadAudio, rail="sources")
def download_audio(effect: DownloadAudio, emit: Emit, /) -> None:
    if downloads is None:
        emit(DownloadFailed(effect, "no download folder"))
        return
    folder = str(downloads)

    def found(answer: Mapping[str, Any]) -> Event:
        now = datetime.now(UTC).astimezone().replace(tzinfo=None)
        added = now.isoformat(timespec="seconds")
        return Downloaded(effect, answer["file"], children.hit(answer["hit"]), added)

    def request(target: str) -> Mapping[str, Any]:
        return {"op": "download", "target": target, "folder": folder}

    def progress(part: float) -> None:
        emit(DownloadProgressed(effect.job, part))

    failed = partial(DownloadFailed, effect)
    _once("download", effect.ref, request, None, progress, emit, failed, found)
