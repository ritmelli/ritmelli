from dataclasses import replace

from ritmelli.features.autoplay.ops.songs import songs
from ritmelli.features.autoplay.ops.with_album_tracks import with_album_tracks
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.ops.without import without
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def drop_similar(state: State, /) -> State:
    return without(state, {e.qid for e in state[QueueState].items if e.similar})


def drop_same_song(state: State, playing: Track, /) -> State:
    heard = set(songs(playing))
    free = (e for e in state[QueueState].items if e.similar and not e.pinned)
    return without(state, {e.qid for e in free if heard & {*songs(e)}})


def drop_unpinned(state: State, playing: str, /) -> State:
    queue, song = state[QueueState], with_album_tracks(state, {playing})
    similar = (item for item in queue.items if item.similar)
    gone = {
        item.qid
        for item in similar
        if not item.pinned
        or song & with_album_tracks(state, {video_of(state, item.ref)})
    }
    left = without(state, gone)[QueueState]
    items = tuple(replace(item, seed_title=None) for item in left.items)
    return state.put(replace(left, items=items))
