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
    entry = waiting.entry
    if entry and waiting.track.ref != track.ref:
        waiting = replace(waiting, entry=None)
        back = _put_back(state, waiting, entry)
        done = _saved(back, waiting) or _wait(back, waiting, reason)
        return replace(done, events=(DeckChanged(moved=True),))
    waiting = replace(waiting, seconds=at)
    instead = _saved(state, waiting) or _first_similar(state, waiting)
    return instead or _wait(state, waiting, reason)


def make_way(state: State, ref: str, /) -> State:
    deck, waiting = state[PlaybackState], state[QueueState].waiting
    silent = deck.status == "loading" and not deck.load_sent
    if waiting is None or not (waiting.tries and silent and ref.startswith("shelf:")):
        return state
    left = _in_queue(state, waiting.entry)
    return left.put(replace(left[PlaybackState], status="ended"))


def _in_queue(state: State, entry: Entry | None, /) -> State:
    if entry is None:
        return state
    left = state.put(replace(state[PlaybackState], track=None))
    if entry.similar and not state[AutoplayState].on:
        return left
    return place(left, entry, entry.pinned or not entry.similar)[0]


def _saved(state: State, waiting: Waiting, /) -> Outcome[Result] | None:
    items = state[QueueState].items
    saved = next((e.qid for e in items if e.ref.startswith("shelf:")), None)
    if saved is None or state[PlaybackState].status == "paused":
        return None
    return went_on(_in_queue(state, waiting.entry), saved)


def _first_similar(state: State, waiting: Waiting, /) -> Outcome[Result] | None:
    deck = state[PlaybackState]
    first = [each for each in state[QueueState].items[:1] if each.similar]
    stays = waiting.tries or waiting.entry or deck.repeat or deck.status == "paused"
    tried = went_on(state) if first and not stays else None
    if tried is None:
        return None
    held = replace(waiting, entry=first[0])
    left = tried.state.put(replace(tried.state[QueueState], waiting=held))
    return replace(tried, state=left.put(state[AutoplayState]))


def _put_back(state: State, waiting: Waiting, entry: Entry, /) -> State:
    queue, deck, track = state[QueueState], state[PlaybackState], waiting.track
    history, played = queue.history, queue.played
    if [each.ref for each in history[-1:]] == [track.ref]:
        history = history[:-1]
    if played[-1:] == (video_of(state, track.ref, track.video),):
        played = played[:-1]
    left = state.put(replace(queue, history=history, played=played))
    back, _ = load(_in_queue(left, entry), track, waiting.seconds, deck.repeat)
    return back.put(replace(back[PlaybackState], status=deck.status))


def _wait(state: State, waiting: Waiting, reason: str, /) -> Outcome[Result]:
    deck, tries, entry = state[PlaybackState], waiting.tries, waiting.entry
    if tries >= MOST_TRIES:
        left = state if entry and entry.similar else retire(state)[0]
        return play_failed(no_retries(left), "queue.play_failed", detail=reason)
    held = replace(waiting, tries=tries + 1)
    queue = replace(state[QueueState], retrying=None, retries=0, waiting=held)
    kept = state.put(queue).put(replace(deck, error=None, load_sent=False))
    again = Wait(min(FIRST_WAIT * 2**tries, LONGEST_WAIT), lane="deck.load")
    return Outcome(kept, effects=() if deck.status == "paused" else (again,))
