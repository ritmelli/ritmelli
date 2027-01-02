from dataclasses import replace

from ritmelli.features.library.ops.heard_as import heard_as
from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.as_record import as_record
from ritmelli.features.queue.ops.near_end import cutoff
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import DeckChanged, TransitionState
from ritmelli.kernel import Constant, Outcome, Result, State

STREAM_RETRIES = Constant(
    2.0, "streams", why="As many new streams as v0.7.0 gets for one track."
)


def retry_before(track: Track | Entry, retries: int, /) -> float:
    if track.duration and track.ref.startswith("youtube:") and retries < STREAM_RETRIES:
        return cutoff(track.duration)
    return 0.0


def retry(state: State, seconds: float, /) -> Outcome[Result] | None:
    deck, queue = state[PlaybackState], state[QueueState]
    track = deck.track
    if track is None or seconds >= retry_before(track, queue.retries):
        return None
    saved = as_record(state, track)
    state = heard_as(state, track.ref, saved.ref)
    state, resolve = load(state, saved, seconds, deck.repeat)
    again = replace(state[QueueState], retrying=track.ref, retries=queue.retries + 1)
    held = state[TransitionState].stage == "planning"
    changed = () if held else (DeckChanged(moved=True),)
    retried = errored(state.put(again), deck.error)
    return Outcome(retried, effects=(resolve,), events=changed)
