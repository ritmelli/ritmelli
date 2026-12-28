from dataclasses import replace

from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.advance import CLOSING, advance
from ritmelli.features.queue.tuning import SKIP_TIMEOUT
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve


def went_ahead(state: State, /, qid: str | None = None) -> Outcome[NowPlaying] | None:
    if state[WindowState].closing:
        return Outcome(state, rejected=CLOSING)
    advanced = advance(state, qid=qid)
    if advanced is None:
        return None
    state, read, resolve = advanced
    deadline = ()
    if isinstance(resolve, Resolve) and resolve.ref.startswith("youtube:"):
        state = state.put(replace(state[PlaybackState], backup=(resolve,)))
        deadline = (Wait(SKIP_TIMEOUT, lane="queue.skip"),)
    changed = (DeckChanged(moved=True),)
    return Outcome(state, effects=(*read, *deadline), events=changed, reply_on=resolve)
