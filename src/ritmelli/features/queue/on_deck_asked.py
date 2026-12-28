from dataclasses import replace

from ritmelli.features.library.ops.played import played
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import DeckAsked
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Result, State, on


@on(DeckAsked)
def deck_asked(state: State, event: DeckAsked, /) -> Outcome[Result]:
    if state[WindowState].closing:
        return Outcome(state)
    leaving = state[PlaybackState].track
    asked = ref_by_video(event.track.ref, event.track.video)
    before = leaving and ref_by_video(leaving.ref, leaving.video)
    if leaving and leaving.ref == asked and before != asked:
        event = replace(event, track=leaving)
        asked = before
    record = played(state, asked)
    kept = before == asked or (record is not None and played(state, before) is record)
    retired, read = retire(state)
    left = state if kept else follow(retired, event.track)
    state, resolve = load(left, event.track, event.start, event.repeat)
    if event.paused:
        state = state.put(replace(state[PlaybackState], status="paused"))
    changed = DeckChanged(moved=True)
    return Outcome(state, effects=(*read, resolve), events=(changed,))
