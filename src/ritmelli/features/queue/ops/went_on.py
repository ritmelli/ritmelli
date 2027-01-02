from dataclasses import replace

from ritmelli.features.playback.ops.errored import errored
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.advance import advance
from ritmelli.features.queue.ops.as_stream import as_stream
from ritmelli.features.queue.ops.link_of import link_of
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import QueueState, Waiting
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Result, State


def went_on(state: State, saved: str | None = None, /) -> Outcome[Result] | None:
    error = state[PlaybackState].error
    items = state[QueueState].items
    advanced = advance(state, qid=saved)
    if advanced is None:
        return None
    state, _, resolve = advanced
    entry = as_stream(state, items[0]) or items[0]
    linked = saved is None and link_of(state, entry.ref)
    if linked or (saved in (None, entry.qid) and entry.ref.startswith("youtube:")):
        waiting = Waiting(track_of(state, entry), 0.0, entry=entry)
        state = state.put(replace(state[QueueState], waiting=waiting))
    changed = (DeckChanged(moved=True),)
    return Outcome(errored(state, error), effects=(resolve,), events=changed)
