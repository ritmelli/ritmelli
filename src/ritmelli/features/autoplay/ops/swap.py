from dataclasses import replace

from ritmelli.features.autoplay.ops.left_out import left_out
from ritmelli.features.autoplay.ops.tempo_of import tempo_of
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack, AlbumTrackFound


def swap(state: State, event: AlbumTrackFound, /) -> State:
    queue, video, track = state[QueueState], event.of.hit.ref, event.track
    similar = (each for each in queue.items if each.similar)
    entry = next((e for e in similar if video_of(state, e.ref) == video), None)
    if track is None or entry is None or track.ref in left_out(state):
        return state
    kinds = {each.hit.ref: each.kind for each in state[AutoplayState].found}
    song = kinds.get(video, entry.kind or "song") == "song"
    if song and event.of.tag == "cover":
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
