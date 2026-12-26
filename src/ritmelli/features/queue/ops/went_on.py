from dataclasses import replace

from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.advance import advance
from ritmelli.features.queue.state import QueueState, Waiting
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Result, State


def went_on(state: State, saved: str | None = None, /) -> Outcome[Result] | None:
    error, items = state[PlaybackState].error, state[QueueState].items
    advanced = advance(state, qid=saved)
    if advanced is None:
        return None
    state, _, resolve = advanced
    match state[PlaybackState].track:
        case Track(ref) as track if ref.startswith("youtube:"):
            waiting = Waiting(track, 0.0, entry=items[0])
            state = state.put(replace(state[QueueState], waiting=waiting))
        case _:
            pass
    changed = (DeckChanged(moved=True),)
    return Outcome(errored(state, error), effects=(resolve,), events=changed)
