from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def _without(state: State, gone: set[str], /) -> State:
    queue = state[QueueState]
    items = tuple(item for item in queue.items if item.qid not in gone)
    order = tuple(qid for qid in queue.built_order if qid not in gone)
    return state.put(replace(queue, items=items, built_order=order))


def drop_similar(state: State, /) -> State:
    items = state[QueueState].items
    return _without(state, {item.qid for item in items if item.similar})


def _with_album_track(state: State, video: str, /) -> set[str]:
    rows = state[AutoplayState].looked_up
    return {video, *(row.track.ref for row in rows if row.track and row.ref == video)}


def drop_unpinned(state: State, playing: str, /) -> State:
    queue, song = state[QueueState], _with_album_track(state, playing)
    gone = {
        item.qid
        for item in queue.items
        if item.similar
        and (
            not item.pinned
            or song & _with_album_track(state, video_of(state, item.ref))
        )
    }
    unnamed = tuple(replace(item, seed_title=None) for item in queue.items)
    return _without(state.put(replace(queue, items=unnamed)), gone)
