from dataclasses import replace

from ritmelli.features.playback.ops.filled import untitled
from ritmelli.features.queue.ops.numbered import numbered
from ritmelli.features.queue.ops.place import after_chosen, place
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State


def _similar_copy(state: State, ref: str, /) -> Entry | None:
    video, items = video_of(state, ref), state[QueueState].items
    similar = (each for each in items if each.similar)
    return next((each for each in similar if video_of(state, each.ref) == video), None)


def _instead_of(old: Entry, entry: Entry, /) -> Entry:
    return replace(
        entry,
        qid=old.qid,
        title=old.title if untitled(entry) else entry.title,
        channel=entry.channel or old.channel,
        duration=entry.duration or old.duration,
    )


def place_chosen(state: State, entry: Entry, first: bool, /) -> tuple[State, int]:
    old = _similar_copy(state, entry.ref)
    if old is None:
        return place(*numbered(state, entry), first)
    before, entry = state[QueueState], _instead_of(old, entry)
    placed, at = place(state, entry, first)
    queue, was = placed[QueueState], before.items.index(old)
    items = tuple(each for each in queue.items if each != old)
    order = tuple(dict.fromkeys(queue.built_order))
    if not first and was < after_chosen(before):
        at, items = was, (*before.items[:was], entry, *before.items[was + 1 :])
    return placed.put(replace(queue, items=items, built_order=order)), at
