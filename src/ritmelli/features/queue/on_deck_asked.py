from dataclasses import replace

from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.video_id import target_of
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.state import DeckAsked
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Result, State, on


@on(DeckAsked)
def deck_asked(state: State, event: DeckAsked, /) -> Outcome[Result]:
    if state[WindowState].closing:
        return Outcome(state)
    leaving, asked = state[PlaybackState].track, event.track.ref
    if event.pending and event.pending is not leaving:
        return Outcome(state)
    downloads = state[LibraryState].downloads
    fetched = {f"shelf:{each.record_id}": each.id for each in downloads}
    same = {asked, video_of(state, asked), fetched.get(asked)}
    kept = leaving is not None and (
        leaving.ref in same or f"youtube:{target_of(leaving.ref)}" in same
    )
    retired, read = retire(state)
    left = state if kept else follow(retired, event.track)
    state, resolve = load(left, event.track, event.start, event.repeat)
    if event.paused:
        state = state.put(replace(state[PlaybackState], status="paused"))
    changed = DeckChanged(moved=True)
    return Outcome(state, effects=(*read, resolve), events=(changed,))
