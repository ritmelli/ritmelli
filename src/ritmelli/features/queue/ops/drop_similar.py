from dataclasses import replace

from ritmelli.features.autoplay.ops.with_album_tracks import with_album_tracks
from ritmelli.features.queue.ops.numbered import numbered
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import State


def drop_similar(state: State, only: set[str] | None = None, /) -> State:
    queue = state[QueueState]
    similar = {item.qid for item in queue.items if item.similar}
    if only is not None:
        similar.intersection_update(only)
    items = tuple(item for item in queue.items if item.qid not in similar)
    order = tuple(qid for qid in queue.built_order if qid not in similar)
    return state.put(replace(queue, items=items, built_order=order))


def replace_similar(state: State, entry: Entry, /) -> tuple[State, Entry]:
    video = video_of(state, entry.ref, entry.video)
    similar = [item for item in state[QueueState].items if item.similar]
    gone = {e.qid for e in similar if video_of(state, e.ref, e.video) == video}
    armed = state[TransitionState].armed
    if armed and any(e.qid == armed.entry.qid for e in similar):
        old = armed.entry
        if video_of(state, old.ref, old.video) == video:
            gone.add(old.qid)
            return drop_similar(state, gone), replace(entry, qid=old.qid)
    return numbered(drop_similar(state, gone), entry)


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
