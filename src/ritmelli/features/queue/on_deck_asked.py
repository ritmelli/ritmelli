from dataclasses import replace

from ritmelli.features.library.ops.played import played
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import Replay, outgoing, retire
from ritmelli.features.queue.ops.video_id import LINK_REFS
from ritmelli.features.queue.ops.video_of import ref_by_video
from ritmelli.features.queue.state import DeckAsked, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Outcome, Result, State, on


@on(DeckAsked)
def deck_asked(state: State, event: DeckAsked, /) -> Outcome[Result]:
    if state[WindowState].closing:
        return Outcome(state)
    leaving, asked = outgoing(state), ref_by_video(event.track.ref, event.track.video)
    kept, hold = False, None
    if leaving:
        before = ref_by_video(leaving.ref, leaving.video)
        if asked in (leaving.ref, before):
            kept = True
        elif record := played(state, asked):
            kept = played(state, before) is record
        if asked.startswith(LINK_REFS) and (kept or leaving.video):
            kept = True
            hold = Replay(leaving, event.start)
    retired, read = retire(state, kept)
    left = retired if kept else follow(retired, event.track)
    state, resolve = load(left, event.track, event.start, event.repeat)
    if hold:
        state = state.put(replace(state[QueueState], waiting=hold))
    if event.paused:
        state = state.put(replace(state[PlaybackState], status="paused"))
    changed = DeckChanged(moved=True)
    return Outcome(state, effects=(*read, resolve), events=(changed,))
