from dataclasses import replace

from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.dropped_before import dropped_before
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Result, State


def retry(state: State, seconds: float, /) -> Outcome[Result] | None:
    deck, queue = state[PlaybackState], state[QueueState]
    track = deck.track
    if (
        track is None
        or (before := dropped_before(track, queue.retries)) is None
        or seconds >= before
    ):
        return None
    state, resolve = load(state, track, seconds, deck.repeat)
    again = replace(state[QueueState], retrying=track.ref, retries=queue.retries + 1)
    changed = (DeckChanged(moved=True),)
    retried = errored(state.put(again), deck.error)
    return Outcome(retried, effects=(resolve,), events=changed)
