from dataclasses import replace

from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.advance import advance
from ritmelli.features.queue.ops.link_of import can_stream
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import QueueState, Waiting
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Result, State


def went_on(
    state: State, saved: str | None = None, tries: int = 0, /
) -> Outcome[Result] | None:
    error, items = state[PlaybackState].error, state[QueueState].items
    going = [each for each in items if saved in (None, each.qid)]
    advanced = advance(state, qid=saved)
    if advanced is None:
        return None
    state, _, resolve = advanced
    if can_stream(state, going[0].ref):
        waiting = Waiting(track_of(state, going[0]), 0.0, tries, going[0])
        state = state.put(replace(state[QueueState], waiting=waiting))
    changed = (DeckChanged(moved=True),)
    return Outcome(errored(state, error), effects=(resolve,), events=changed)
