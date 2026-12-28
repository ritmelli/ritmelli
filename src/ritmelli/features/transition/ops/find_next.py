from dataclasses import replace

from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.as_stream import as_stream
from ritmelli.features.queue.ops.video_id import LINK_REFS
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State


def matches(state: State, head: Entry, ref: str, /) -> bool:
    if head.ref == ref:
        return True
    streamed = as_stream(state, head) if ref.startswith(LINK_REFS) else None
    return streamed is not None and streamed.ref == ref


def find_next(state: State, /) -> Outcome[Result]:
    transition, items = state[TransitionState], state[QueueState].items
    if not items:
        return Outcome(state.put(replace(transition, stage="due")))
    return find_as(state, items[0])


def find_as(state: State, head: Entry, /) -> Outcome[Result]:
    transition, queue = state[TransitionState], state[QueueState]
    kept = queue
    if not head.ref.startswith(LINK_REFS):
        kept = replace(queue, items=(head, *queue.items[1:]))
    finding = replace(transition, stage="finding", qid=head.qid)
    track = state[PlaybackState].track
    on_air = track.ref if track and head.similar else None
    found = find_stream(head.ref, "transition.next", head.similar, on_air)
    return Outcome(state.put(kept).put(finding), effects=(found,))
