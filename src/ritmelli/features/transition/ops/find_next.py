from dataclasses import replace

from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.video_id import LINK_REFS
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State


def find_next(state: State, /) -> Outcome[Result]:
    transition, items = state[TransitionState], state[QueueState].items
    if not items:
        return Outcome(state.put(replace(transition, stage="due")))
    return find_as(state, items[0])


def find_as(state: State, head: Entry, /) -> Outcome[Result]:
    transition, queue = state[TransitionState], state[QueueState]
    target = head.ref
    if target.startswith(LINK_REFS) and queue.items[0].ref.startswith("shelf:"):
        head = replace(queue.items[0], job=target)
    elif target.startswith("shelf:"):
        head = replace(head, job=None)
    kept = replace(queue, items=(head, *queue.items[1:]))
    finding = replace(transition, stage="finding", qid=head.qid)
    track = state[PlaybackState].track
    on_air = track.ref if track and head.similar else None
    found = find_stream(target, "transition.next", head.similar, on_air)
    return Outcome(state.put(kept).put(finding), effects=(found,))
