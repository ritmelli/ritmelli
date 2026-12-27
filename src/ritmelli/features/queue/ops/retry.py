from dataclasses import replace

from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.near_end import STREAM_DROPPED
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Constant, Outcome, Result, State

STREAM_RETRIES = Constant(
    2.0, "streams", why="As many new streams as v0.7.0 gets for one track."
)


def dropped_before(track: Track, retries: int, /) -> float | None:
    """The second before which an end of the track is a drop that gets a new stream."""
    if not track.duration or not track.ref.startswith("youtube:"):
        return None
    return None if retries >= int(STREAM_RETRIES) else track.duration - STREAM_DROPPED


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
