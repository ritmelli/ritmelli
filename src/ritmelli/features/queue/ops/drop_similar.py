from dataclasses import replace

from ritmelli.features.autoplay.ops.with_album_tracks import with_album_tracks
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.ops.without import without
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def drop_similar(state: State, /) -> State:
    items = state[QueueState].items
    return without(state, {item.qid for item in items if item.similar})


def drop_unpinned(state: State, playing: str, /) -> State:
    queue, song = state[QueueState], with_album_tracks(state, {playing})
    gone = {
        item.qid
        for item in queue.items
        if item.similar
        and (
            not item.pinned
            or song & with_album_tracks(state, {video_of(state, item.ref)})
        )
    }
    unnamed = tuple(replace(item, seed_title=None) for item in queue.items)
    return without(state.put(replace(queue, items=unnamed)), gone)
