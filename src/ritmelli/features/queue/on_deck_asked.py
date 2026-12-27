from dataclasses import replace

from ritmelli.features.library.ops.played import played
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.state import DeckAsked
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Result, State, on


def _same_song(state: State, ref: str, asked: str, /) -> bool:
    if ref == asked:
        return True
    record = played(state, asked)
    return record is not None and played(state, ref) is record


@on(DeckAsked)
def deck_asked(state: State, event: DeckAsked, /) -> Outcome[Result]:
    if state[WindowState].closing:
        return Outcome(state)
    leaving, asked = state[PlaybackState].track, event.track.ref
    kept = leaving is not None and _same_song(state, leaving.ref, asked)
    retired, read = retire(state)
    left = state if kept else follow(retired, event.track)
    state, resolve = load(left, event.track, event.start, event.repeat)
    if event.paused:
        state = state.put(replace(state[PlaybackState], status="paused"))
    changed = DeckChanged(moved=True)
    return Outcome(state, effects=(*read, resolve), events=(changed,))
