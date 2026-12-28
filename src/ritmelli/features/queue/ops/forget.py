from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.edit_history import edit_history
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State


def forget(state: State, ref: str, /) -> State:
    def matches(each: Entry | Track) -> bool:
        return ref_by_video(each.ref, each.video) == ref

    queue = state[QueueState]
    gone = {item.qid for item in queue.items if matches(item)}
    items = tuple(item for item in queue.items if item.qid not in gone)
    order = tuple(qid for qid in queue.built_order if qid not in gone)
    left = replace(queue, items=items, built_order=order)
    held = queue.waiting
    entry = held and held.entry
    if entry and matches(entry):
        entry = None
    left = edit_history(left, lambda track: None if matches(track) else track, entry)
    return state.put(left)
