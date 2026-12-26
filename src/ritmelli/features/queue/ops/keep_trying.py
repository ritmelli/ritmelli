from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.place import place
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.features.queue.tuning import FIRST_WAIT, LONGEST_WAIT, MOST_TRIES
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.offline import offline


def keep_trying(state: State, reason: str, /) -> Outcome[Result] | None:
    queue = state[QueueState]
    waits = offline(reason) and (queue.waiting or queue.retrying)
    match state[PlaybackState]:
        case PlaybackState(Track() as track, anchor=Anchor(seconds=at)) if waits:
            waiting = queue.waiting or Waiting(track, at)
        case _:
            return None
    match waiting:
        case Waiting(Track(ref), entry=Entry() as entry) if ref != track.ref:
            back = _put_back(state, waiting, entry)
            waited = _wait(back, replace(waiting, entry=None), reason)
            return replace(waited, events=(DeckChanged(moved=True),))
        case _:
            waiting = replace(waiting, seconds=at)
            return _instead(state, waiting) or _wait(state, waiting, reason)


def _instead(state: State, waiting: Waiting, /) -> Outcome[Result] | None:
    queue, deck, entry = state[QueueState], state[PlaybackState], waiting.entry
    if deck.status == "paused":
        return None
    saved = next((e.qid for e in queue.items if e.ref.startswith("shelf:")), None)
    if saved is not None:
        if entry is not None:
            state, _ = place(state.put(replace(deck, track=None)), entry, True)
        return went_on(state, saved)
    first = [each for each in queue.items[:1] if each.similar]
    if not first or waiting.tries or entry is not None or deck.repeat:
        return None
    tried = went_on(state)
    if tried is None:
        return None
    held = replace(waiting, entry=first[0])
    left = tried.state.put(replace(tried.state[QueueState], waiting=held))
    return replace(tried, state=left.put(state[AutoplayState]))


def _put_back(state: State, waiting: Waiting, entry: Entry, /) -> State:
    queue, deck, track = state[QueueState], state[PlaybackState], waiting.track
    history, played = queue.history, queue.played
    if [each.ref for each in history[-1:]] == [track.ref]:
        track, history = history[-1], history[:-1]
    if played[-1:] == (video_of(state, track.ref, track.video),):
        played = played[:-1]
    left = state.put(replace(queue, history=history, played=played))
    placed, _ = place(left, entry, True)
    back, _ = load(placed, track, waiting.seconds, deck.repeat)
    return back.put(replace(back[PlaybackState], status=deck.status))


def _wait(state: State, waiting: Waiting, reason: str, /) -> Outcome[Result]:
    deck, tries = state[PlaybackState], waiting.tries
    if tries >= int(MOST_TRIES):
        left, _ = retire(state)
        return play_failed(no_retries(left), "queue.play_failed", detail=reason)
    held = replace(waiting, tries=tries + 1)
    queue = replace(state[QueueState], retrying=None, retries=0, waiting=held)
    kept = state.put(queue).put(replace(deck, error=None, load_sent=False))
    again = Wait(min(FIRST_WAIT * 2**tries, LONGEST_WAIT), lane="deck.load")
    return Outcome(kept, effects=() if deck.status == "paused" else (again,))
