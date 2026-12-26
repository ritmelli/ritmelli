from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def _without(state: State, left: set[str], /) -> State:
    queue = state[QueueState]
    items = tuple(item for item in queue.items if item.qid not in left)
    order = tuple(qid for qid in queue.built_order if qid not in left)
    return state.put(replace(queue, items=items, built_order=order))


def drop_similar(state: State, /) -> State:
    items = state[QueueState].items
    return _without(state, {item.qid for item in items if item.similar})


def _same_song(state: State, video: str, /) -> set[str]:
    rows = state[AutoplayState].looked_up
    pairs = ((row.ref, row.track.ref) for row in rows if row.track is not None)
    return {video}.union(*(pair for pair in pairs if video in pair))


def drop_unpinned(state: State, playing: str, /) -> State:
    queue, same = state[QueueState], _same_song(state, playing)
    left = {
        item.qid
        for item in queue.items
        if item.similar and (not item.pinned or video_of(state, item.ref) in same)
    }
    unnamed = tuple(replace(item, seed_title=None) for item in queue.items)
    return _without(state.put(replace(queue, items=unnamed)), left)
