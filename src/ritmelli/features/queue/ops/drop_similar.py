from dataclasses import replace

from ritmelli.features.autoplay.ops.with_album_tracks import with_album_tracks
from ritmelli.features.queue.ops.numbered import numbered
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def _drop(state: State, similar: set[str], /) -> State:
    queue = state[QueueState]
    items = tuple(item for item in queue.items if item.qid not in similar)
    order = tuple(qid for qid in queue.built_order if qid not in similar)
    return state.put(replace(queue, items=items, built_order=order))


def drop_similar(state: State, /) -> State:
    return _drop(state, {item.qid for item in state[QueueState].items if item.similar})


def replace_similar(state: State, entry: Entry, /) -> tuple[State, Entry]:
    video = video_of(state, entry.ref, entry.video)
    similar = {
        item.qid
        for item in state[QueueState].items
        if item.similar and video_of(state, item.ref, item.video) == video
    }
    left = _drop(state, similar)
    armed = state[TransitionState].armed
    if (
        armed
        and armed.entry.qid in similar
        and video_of(state, armed.entry.ref, armed.entry.video) == video
    ):
        return left, replace(entry, qid=armed.entry.qid)
    return numbered(left, entry)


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
