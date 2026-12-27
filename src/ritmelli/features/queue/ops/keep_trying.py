from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.place import place
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.trial import in_trial, trial
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.features.queue.tuning import FIRST_WAIT, LONGEST_WAIT, MOST_TRIES
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.offline import offline


class _TryingSimilar(Waiting):
    """The interrupted track waits while a recommendation loads on the deck."""


def keep_trying(state: State, reason: str, /) -> Outcome[Result] | None:
    queue = state[QueueState]
    waits = offline(reason) and (queue.waiting or queue.retrying)
    match state[PlaybackState]:
        case PlaybackState(Track() as track, anchor=Anchor(seconds=at)) if waits:
            waiting = queue.waiting or Waiting(track, at)
        case _:
            return None
    if isinstance(waiting, _TryingSimilar):
        back = _put_back(state, waiting)
        waiting = Waiting(waiting.track, waiting.seconds)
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
    stays = state[AutoplayState].on or not entry.similar
    return place(left, entry, entry.pinned or not entry.similar)[0] if stays else left


def _saved(state: State, waiting: Waiting, /) -> Outcome[Result] | None:
    saved = [e.qid for e in state[QueueState].items if e.ref.startswith("shelf:")]
    if not saved or state[PlaybackState].status == "paused":
        return None
    return went_on(_in_queue(state, waiting.entry), saved[0])


def _first_similar(state: State, waiting: Waiting, /) -> Outcome[Result] | None:
    deck, items = state[PlaybackState], state[QueueState].items
    stays = waiting.tries or waiting.entry or deck.repeat or deck.status == "paused"
    if stays or not (items and items[0].similar and (tried := went_on(state))):
        return None
    before, advanced = state[QueueState], tried.state[QueueState]
    left = replace(
        advanced,
        history=trial(advanced.history, before.history),
        played=trial(advanced.played, before.played),
        waiting=_TryingSimilar(waiting.track, waiting.seconds, entry=items[0]),
    )
    return replace(tried, state=tried.state.put(left).put(state[AutoplayState]))


def _put_back(state: State, waiting: Waiting, /) -> State:
    queue, deck, track = state[QueueState], state[PlaybackState], waiting.track
    history, played = queue.history, queue.played
    if in_trial(history):
        history = history.before
    elif [each.ref for each in history[-1:]] == [track.ref]:
        history = history[:-1]
    if played[-1:] == (video_of(state, track.ref, track.video),):
        played = played.before if in_trial(played) else played[:-1]
    left = state.put(replace(queue, history=history, played=played))
    back, _ = load(_in_queue(left, waiting.entry), track, waiting.seconds, deck.repeat)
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
