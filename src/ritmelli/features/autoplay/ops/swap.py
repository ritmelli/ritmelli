from dataclasses import replace

from ritmelli.features.autoplay.ops.left_out import left_out
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack


def replaced(state: State, old: Entry, ref: str, /) -> State:
    transition = state[TransitionState]
    if transition.burst and transition.qid == old.qid and old.ref != ref:
        return given_up(state, "finding").state
    return state


def swap(state: State, video: str, track: AlbumTrack | None, /) -> State:
    queue = state[QueueState]
    entry = next(
        (each for each in queue.items if each.similar and each.ref == video), None
    )
    if track is None or entry is None or track.ref in left_out(state):
        return state
    state = replaced(state, entry, track.ref)
    items = tuple(
        swapped(state, each, track) if each is entry else each for each in queue.items
    )
    return state.put(replace(queue, items=items))


def swapped(state: State, entry: Entry, track: AlbumTrack | None, /) -> Entry:
    if track is None:
        return entry
    return replace(
        entry,
        ref=track.ref,
        video=None,
        title=track.title,
        album_title=None,
        album_artist=None,
        duration=track.duration,
        channel=track.artist,
        thumb=track.cover or entry.thumb,
        kind="song",
        tempo=tempo_of(state, track.ref),
    )
