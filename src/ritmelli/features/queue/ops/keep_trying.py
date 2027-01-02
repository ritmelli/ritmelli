from dataclasses import replace

from ritmelli.audio.effects import PREPARED, LoadDeck
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.ops.lufs_of import lufs_of
from ritmelli.features.playback.ops.load import load
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.loads_another import loads_another
from ritmelli.features.queue.ops.no_retries import no_retries
from ritmelli.features.queue.ops.place import place
from ritmelli.features.queue.ops.play_failed import play_failed
from ritmelli.features.queue.ops.retire import retire
from ritmelli.features.queue.ops.retry import retry_before
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.ops.video_of import video_of
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.features.queue.tuning import FIRST_WAIT, LONGEST_WAIT, MOST_TRIES
from ritmelli.features.transition.state import DeckChanged, TransitionState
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
    if loads_another(state, track, waiting):
        return back_to_wait(state, waiting, reason)
    waiting = replace(waiting, seconds=at)
    ready = _prepared(state, waiting) or _saved(state, waiting)
    instead = ready or _first_similar(state, waiting)
    return instead or _wait(state, waiting, reason)


def back_to_wait(state: State, waiting: Waiting, reason: str, /) -> Outcome[Result]:
    back, waiting = _put_back(state, waiting), replace(waiting, entry=None)
    done = _saved(back, waiting) or _wait(back, waiting, reason)
    return replace(done, events=(DeckChanged(moved=True),))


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


def _prepared(state: State, waiting: Waiting, /) -> Outcome[Result] | None:
    paused = state[PlaybackState].status == "paused"
    read = state[TransitionState].stage == "planning" and not paused
    if not (read and (tried := _instead(state, waiting))):
        return None
    track = track_of(state, state[QueueState].items[0])
    video = video_of(state, track.ref, track.video)
    lufs = lufs_of(state, track.ref, video)
    before = retry_before(track, tried.state[QueueState].retries)
    plays = LoadDeck(
        PREPARED, 0.0, False, lufs, video, retry_before=before, lane="deck.load"
    )
    deck = replace(tried.state[PlaybackState], track=track, load_sent=True)
    return replace(tried, state=tried.state.put(deck), effects=(plays,))


def _first_similar(state: State, waiting: Waiting, /) -> Outcome[Result] | None:
    deck, queue = state[PlaybackState], state[QueueState]
    stays = waiting.tries or waiting.entry or deck.repeat or deck.status == "paused"
    first = queue.items[0] if queue.items else None
    if stays or first is None or not first.similar:
        return None
    return _instead(state, waiting)


def _instead(state: State, waiting: Waiting, /) -> Outcome[Result] | None:
    queue = state[QueueState]
    if (tried := went_on(state.put(replace(queue, history=(), played=())))) is None:
        return None
    first, *items = queue.items
    after, held = tried.state[QueueState], replace(waiting, entry=first)
    history, played = (*queue.history, *after.history), (*queue.played, *after.played)
    order = tuple(qid for qid in queue.built_order if qid != first.qid)
    after = replace(after, items=tuple(items), built_order=order)
    left = replace(after, history=history, played=played, waiting=held)
    return replace(tried, state=tried.state.put(left).put(state[AutoplayState]))


def _put_back(state: State, waiting: Waiting, /) -> State:
    queue, deck, track = state[QueueState], state[PlaybackState], waiting.track
    history, played = queue.history, queue.played
    if [each.ref for each in history[-1:]] == [track.ref]:
        history = history[:-1]
    if played[-1:] == (video_of(state, track.ref, track.video),):
        played = played[:-1]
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
