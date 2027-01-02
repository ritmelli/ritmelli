import re
import unicodedata
from dataclasses import dataclass, replace

from ritmelli.features.autoplay.ops.ask_album_tracks import ask_album_tracks
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.state import TempoAsked
from ritmelli.features.playback.ops.record_track import record_track
from ritmelli.features.playback.ops.resumed import resumed
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.as_record import as_record
from ritmelli.features.queue.ops.entry_of import entry_of
from ritmelli.features.queue.ops.from_youtube import from_youtube
from ritmelli.features.queue.ops.next_changed import next_changed
from ritmelli.features.queue.ops.numbered import numbered
from ritmelli.features.queue.ops.place import after_chosen, place
from ritmelli.features.queue.ops.shelved import shelved
from ritmelli.features.queue.ops.take import take
from ritmelli.features.queue.ops.too_long import too_long
from ritmelli.features.queue.ops.track_video import track_video
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import DeckAsked, Entry, QueueState
from ritmelli.features.transition.ops.forget_swapped import forget_swapped
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Constant, Outcome, Rejected, Result, State, on
from ritmelli.sources.effects import Hit, SongsFound, TracksFound

SHORTEST_SONG = Constant(
    4, "characters", why="A shorter name sits in too many titles to mark a version."
)
BRACKETS = re.compile(r"[(\[].*?[)\]]")
NOT_A_LETTER = re.compile(r"[^a-z ]")
NOT_A_LETTER_OR_DIGIT = re.compile(r"[^a-z0-9 ]")
VERSION = re.compile(
    r"\b(?:ao vivo|live|remix|slowed|sped up|speed up|acustic[oa]|acoustic|cover"
    r"|karaoke|instrumental|reverb|8d|versao)\b"
)


@dataclass(frozen=True)
class Requested(Result):
    outcome: str
    title: str | None
    position: int | None


def _plain(text: str, dropped: re.Pattern[str], /) -> str:
    folded = unicodedata.normalize("NFKD", text.lower())
    bare = "".join(each for each in folded if not unicodedata.combining(each))
    return " ".join(dropped.sub(" ", bare).split())


def _unasked(text: str, hit: Hit, /) -> bool:
    asked = f" {_plain(text, NOT_A_LETTER_OR_DIGIT)} "
    version = VERSION.search(_plain(hit.title, NOT_A_LETTER_OR_DIGIT))
    return version is not None and f" {version[0]} " not in asked


def _same_song(song: str, hit: Hit, /) -> bool:
    return len(song) >= SHORTEST_SONG and song in _plain(hit.title, NOT_A_LETTER)


def _other(state: State, hits: tuple[Hit, ...], /) -> Hit | None:
    queue, deck = state[QueueState], state[PlaybackState].track or Track("", "")
    played = (video_of(state, ref) for ref in queue.played)
    held = (video_of(state, each.ref, each.video) for each in queue.items)
    seen = {video_of(state, deck.ref, deck.video), *played, *held}
    song = _plain(BRACKETS.sub(" ", deck.title.split(" - ")[-1]), NOT_A_LETTER)
    fits = (hit for hit in hits if hit.ref not in seen and not _same_song(song, hit))
    return next(fits, None)


def _chosen(
    state: State, event: TracksFound | SongsFound, choice: str, /
) -> Hit | None:
    if choice == "another":
        return _other(state, event.hits)
    if choice == "exact":
        fits = (hit for hit in event.hits if not _unasked(event.of.text, hit))
        return next(fits, event.hits[0])
    return event.hits[0]


def _picked(state: State, hit: Hit, /) -> Track:
    record = shelved(state, hit.ref.removeprefix("youtube:"))
    if record is None:
        tempo, video = tempo_of(state, hit.ref), track_video(state, hit.ref)
        return Track(
            hit.ref,
            hit.title,
            hit.duration,
            hit.channel,
            hit.thumb,
            tempo,
            video,
            from_youtube=from_youtube(hit.ref),
        )
    return record_track(state, record)


def _asked(state: State, track: Track, title: str, /) -> Outcome[Requested]:
    asked = DeckAsked(as_record(state, track), 0.0, False)
    said = Requested("playing_now", title, None)
    return Outcome(state, events=(asked,), result=said)


def _placed(state: State, entry: Entry, old: Entry | None, /) -> tuple[State, int]:
    if old is None:
        return place(*numbered(state, entry), False)
    before, entry = state[QueueState], replace(entry, qid=old.qid)
    placed, at = place(state, entry, False)
    queue, was = placed[QueueState], before.items.index(old)
    items = tuple(each for each in queue.items if each != old)
    order = tuple(dict.fromkeys(queue.built_order))
    if was < after_chosen(before):
        at, items = was, (*before.items[:was], entry, *before.items[was + 1 :])
    return placed.put(replace(queue, items=items, built_order=order)), at


def _added(
    state: State, track: Track, now: bool, old: Entry | None, /
) -> Outcome[Requested]:
    if too_long(track.duration):
        return Outcome(state, rejected=Rejected("request.too_long"))
    if now or state[PlaybackState].status in ("idle", "ended"):
        taken = take(state, old.qid) if old else None
        return _asked(taken[0] if taken else state, track, track.title)
    placed, at = _placed(state, entry_of(track), old)
    ordered = order_by_tempo(placed)
    said = Requested("queued", track.title, at + 1)
    was_first = state[QueueState].items[:1] == (old,)
    swapped = (NextChanged(),) if was_first else ()
    events = (*swapped, *next_changed(state, ordered.state), TempoAsked())
    events = (*events, *ask_album_tracks(ordered))
    left = forget_swapped(state, ordered.state)
    return Outcome(left.state, left.effects, events, said)


def _queued(state: State, track: Track, now: bool, /) -> Outcome[Requested]:
    items, video = state[QueueState].items, video_of(state, track.ref)
    held = [video_of(state, each.ref, each.video) for each in items]
    same = [at for at, each in enumerate(held) if each == video]
    first = items[same[0]] if same else None
    taken = take(state, first.qid) if now and first else None
    if taken is not None:
        return _asked(*taken, track.title)
    chosen = [at for at in same if not items[at].similar]
    if chosen:
        said = Requested("already_queued", track.title, chosen[0] + 1)
        return Outcome(state, result=said)
    return _added(state, track, now, first)


def answered(state: State, event: TracksFound | SongsFound, /) -> Outcome[Requested]:
    if not event.hits:
        return Outcome(state, result=Requested("not_found", None, None))
    mode, _, choice = event.of.tag.partition(" ")
    hit = _chosen(state, event, choice)
    if hit is None:
        return Outcome(state, result=Requested("no_other_found", None, None))
    track = _picked(state, hit)
    deck = state[PlaybackState]
    deck_video = (
        video_of(state, deck.track.ref, deck.track.video) if deck.track else None
    )
    on_deck = deck_video == video_of(state, track.ref)
    if on_deck and deck.status in ("loading", "playing", "paused"):
        going = resumed(state)
        said = Requested("already_playing", track.title, None)
        return Outcome(going.state, going.effects, going.events, result=said)
    now = mode == "now" or deck.status == "paused"
    return _queued(state, track, now)


@on(TracksFound)
def tracks_found(state: State, event: TracksFound, /) -> Outcome[Requested]:
    return answered(state, event)
