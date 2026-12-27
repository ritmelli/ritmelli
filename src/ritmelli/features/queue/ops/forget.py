from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.trial import edit_history
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State


def forget(state: State, ref: str, /) -> State:
    def kept[T: Entry | Track](each: T) -> T | None:
        return None if ref_by_video(each.ref, each.video) == ref else each

    queue = state[QueueState]
    gone = {item.qid for item in queue.items if not kept(item)}
    items = tuple(item for item in queue.items if item.qid not in gone)
    order = tuple(qid for qid in queue.built_order if qid not in gone)
    left = edit_history(queue, kept)
    return state.put(replace(left, items=items, built_order=order))
