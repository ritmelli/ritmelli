from dataclasses import replace

from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.edit_history import edit_history
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def forget(state: State, ref: str, /) -> State:
    def kept(track: Track) -> Track | None:
        return None if ref_by_video(track.ref, track.video) == ref else track

    queue = state[QueueState]
    gone = {
        item.qid for item in queue.items if ref_by_video(item.ref, item.video) == ref
    }
    items = tuple(item for item in queue.items if item.qid not in gone)
    order = tuple(qid for qid in queue.built_order if qid not in gone)
    entry = queue.waiting and queue.waiting.entry
    if entry and ref_by_video(entry.ref, entry.video) == ref:
        entry = None
    left = edit_history(queue, kept, entry)
    return state.put(replace(left, items=items, built_order=order))
