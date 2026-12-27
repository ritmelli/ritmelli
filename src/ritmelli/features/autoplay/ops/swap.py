from dataclasses import replace

from ritmelli.features.autoplay.ops.known_songs import known_songs
from ritmelli.features.autoplay.ops.left_out import left_out
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.ops.with_album_tracks import with_album_tracks
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack


def swap(state: State, video: str, track: AlbumTrack | None, /) -> State:
    queue = state[QueueState]
    similar = (each for each in queue.items if each.similar)
    entry = next((e for e in similar if video_of(state, e.ref) == video), None)
    if track is None or entry is None:
        return state
    out = left_out(state)
    if track.ref in with_album_tracks(state, out - {video, track.ref}):
        if entry.pinned:
            return state
        items = tuple(each for each in queue.items if each is not entry)
        order = tuple(qid for qid in queue.built_order if qid != entry.qid)
        return state.put(replace(queue, items=items, built_order=order))
    if track.ref in out or video in known_songs(state):
        return state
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
