from dataclasses import replace

from ritmelli.features.queue.ops.trial import edit_history
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def forget(state: State, ref: str, /) -> State:
    queue = state[QueueState]
    gone = {
        item.qid for item in queue.items if ref_by_video(item.ref, item.video) == ref
    }
    items = tuple(item for item in queue.items if item.qid not in gone)
    order = tuple(qid for qid in queue.built_order if qid not in gone)
    history = edit_history(
        queue.history,
        lambda tracks: tuple(t for t in tracks if ref_by_video(t.ref, t.video) != ref),
    )
    left = replace(queue, items=items, built_order=order, history=history)
    held = queue.waiting
    if held and held.entry and ref_by_video(held.entry.ref, held.entry.video) == ref:
        left = replace(left, waiting=replace(held, entry=None))
    return state.put(left)
