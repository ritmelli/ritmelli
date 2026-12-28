from dataclasses import replace

from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.follow import follow
from ritmelli.features.queue.ops.retire import retire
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
    if event.replacing is not None:
        deck = state[PlaybackState]
        if deck.anchor is not event.replacing or deck.load_sent:
            return Outcome(state)
        event = replace(event, repeat=deck.repeat, paused=deck.status == "paused")
    downloads = state[LibraryState].downloads
    fetched = {f"shelf:{each.record_id}": each.id for each in downloads}
    same = {asked, video_of(state, asked), fetched.get(asked)}
    kept = leaving is not None and leaving.ref in same
    retired, read = retire(state)
    left = state if kept else follow(retired, event.track)
    state, resolve = load(left, event.track, event.start, event.repeat)
    if event.paused:
        state = state.put(replace(state[PlaybackState], status="paused"))
    changed = DeckChanged(moved=True)
    if event.of is not None:
        return Outcome(state, reply_on=resolve, events=(changed,))
    return Outcome(state, effects=(*read, resolve), events=(changed,))
