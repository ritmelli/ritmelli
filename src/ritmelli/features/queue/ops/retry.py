from dataclasses import replace

from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.near_end import end_begins
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Constant, Outcome, Result, State

STREAM_RETRIES = Constant(
    2.0, "streams", why="As many new streams as v0.7.0 gets for one track."
)


def dropped_before(state: State, /) -> float | None:
    deck, queue = state[PlaybackState], state[QueueState]
    track = deck.track
    if track is None or not track.duration or not track.ref.startswith("youtube:"):
        return None
    return None if queue.retries >= int(STREAM_RETRIES) else end_begins(track.duration)


def retry(state: State, seconds: float, /) -> Outcome[Result] | None:
    deck, queue = state[PlaybackState], state[QueueState]
    before = dropped_before(state)
    if (track := deck.track) is None or before is None or seconds >= before:
        return None
    state, resolve = load(state, track, seconds, deck.repeat)
    again = replace(state[QueueState], retrying=track.ref, retries=queue.retries + 1)
    changed = (DeckChanged(moved=True),)
    retried = errored(state.put(again), deck.error)
    return Outcome(retried, effects=(resolve,), events=changed)
