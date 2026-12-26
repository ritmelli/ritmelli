from dataclasses import replace

from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.ops.without import without
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def forget(state: State, ref: str, /) -> State:
    queue = state[QueueState]
    gone = {
        item.qid for item in queue.items if ref_by_video(item.ref, item.video) == ref
    }
    history = tuple(
        track for track in queue.history if ref_by_video(track.ref, track.video) != ref
    )
    return without(state.put(replace(queue, history=history)), gone)
