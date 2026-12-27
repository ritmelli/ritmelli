from dataclasses import replace

from ritmelli.features.autoplay.ops.with_album_tracks import with_album_tracks
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def drop_similar(state: State, video: str | None = None, /) -> State:
    queue = state[QueueState]
    similar = {
        item.qid
        for item in queue.items
        if item.similar
        and (video is None or video_of(state, item.ref, item.video) == video)
    }
    items = tuple(item for item in queue.items if item.qid not in similar)
    order = tuple(qid for qid in queue.built_order if qid not in similar)
    return state.put(replace(queue, items=items, built_order=order))


def drop_unpinned(state: State, playing: str, /) -> State:
    queue, song = state[QueueState], with_album_tracks(state, {playing})
    similar = (item for item in queue.items if item.similar)
    gone = {
        item.qid
        for item in similar
        if not item.pinned
        or song & with_album_tracks(state, {video_of(state, item.ref)})
    }
    left = (item for item in queue.items if item.qid not in gone)
    items = tuple(replace(item, seed_title=None) for item in left)
    order = tuple(qid for qid in queue.built_order if qid not in gone)
    return state.put(replace(queue, items=items, built_order=order))
