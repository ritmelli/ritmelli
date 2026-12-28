from dataclasses import replace

from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.ops.try_again import try_again
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State


def find_next(state: State, /, retry: bool = False) -> Outcome[Result]:
    transition, items = state[TransitionState], state[QueueState].items
    if not items:
        return Outcome(
            state.put(replace(transition, stage="due", qid=None, burst=None))
        )
    if (
        retry
        and items[0].similar
        and state[PlaybackState].status in ("paused", "loading")
    ):
        held = replace(transition, stage="due", qid=items[0].qid, burst="asked")
        return Outcome(state.put(held), effects=try_again(state))
    return find_as(state, items[0])


def find_as(state: State, head: Entry, /) -> Outcome[Result]:
    transition, queue = state[TransitionState], state[QueueState]
    kept = replace(queue, items=(head, *queue.items[1:]))
    finding = replace(transition, stage="finding", qid=head.qid, burst=None)
    track = state[PlaybackState].track
    on_air = track.ref if track and head.similar else None
    found = find_stream(head.ref, "transition.next", head.similar, on_air)
    return Outcome(state.put(kept).put(finding), effects=(found,))
