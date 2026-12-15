from dataclasses import replace

from ritmelli.features.playback.ops.find_stream import find_stream
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State


def find_next(state: State, /) -> Outcome[Result]:
    transition, items = state[TransitionState], state[QueueState].items
    if not items:
        return Outcome(state.put(replace(transition, stage="due")))
    head = items[0]
    finding = replace(transition, stage="finding", qid=head.qid)
    track = state[PlaybackState].track
    on_air = track.ref if track and head.similar else None
    found = find_stream(
        head.ref, "transition.next", similar=head.similar, on_air=on_air
    )
    return Outcome(state.put(finding), effects=(found,))
