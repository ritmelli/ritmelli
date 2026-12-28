from dataclasses import replace

import pytest

from ritmelli.audio import effects
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_ended import deck_ended
from ritmelli.features.queue.on_deck_ended_test import DROPPED_LOAD
from ritmelli.features.queue.on_deck_started import deck_started
from ritmelli.features.queue.on_position_read import position_read
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.on_stream_asked import stream_asked
from ritmelli.features.queue.on_waited import waited
from ritmelli.features.queue.on_waited_test import ENDED
from ritmelli.features.queue.ops import keep_trying_test as retry
from ritmelli.features.queue.ops.advance import advance
from ritmelli.features.queue.ops.change_copies import change_copies
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.keep_trying_test import MINE, NEAR, NEW, SIMILAR
from ritmelli.features.queue.ops.retry_test import DROPPED, RESOLVE
from ritmelli.features.queue.previous import Previous
from ritmelli.features.queue.state import QueueState, StreamAsked, Waiting
from ritmelli.kernel import Rejected, State
from ritmelli.kernel.codec import encode
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed
from ritmelli.testing import run

SONG = replace(DROPPED, duration=210.0)
TRIAL = Resolve(SIMILAR.ref, similar=True, lane="deck.load")


def _queue(count: int) -> QueueState:
    played = tuple(f"youtube:{n:011d}" for n in range(count))
    history = tuple(Track(ref, ref) for ref in played[-50:])
    return QueueState((SIMILAR, NEAR), history, played=played, next_qid=6)


def trial(queue: QueueState) -> State:
    playing = State().put(queue).put(PlaybackState(SONG, "playing"))
    dropped = deck_ended(playing, effects.DeckEnded(DROPPED_LOAD, 1, 32.0))
    tried = resolve_failed(dropped.state, ResolveFailed(RESOLVE, retry.DOWN))
    assert tried.effects == (replace(TRIAL, ref=queue.items[0].ref),)
    return tried.state


def recover(tried: State, lookup: Resolve = TRIAL) -> State:
    failed = resolve_failed(tried, ResolveFailed(lookup, retry.DOWN))
    assert failed.effects == retry.AGAIN
    elapsed = waited(failed.state, replace(ENDED, of=retry.AGAIN[0]))
    assert elapsed.events == (StreamAsked(),)
    asked = stream_asked(elapsed.state, StreamAsked())
    assert asked.effects == (RESOLVE,)
    return _started(asked.state, RESOLVE, 32.0)


def _started(state: State, lookup: Resolve = TRIAL, start: float = 0.0) -> State:
    found = resolved(state, Resolved(lookup, DROPPED_LOAD.stream))
    load = found.reply_on
    assert isinstance(load, effects.LoadDeck) and load.start == start
    back = deck_started(found.state, effects.DeckStarted(load, 2, start)).state
    assert back[PlaybackState].status == "playing"
    return back


def _previous(state: State, history: tuple[Track, ...]) -> None:
    previous = Previous(track=True)
    for track in reversed(history):
        done = run(state, previous)
        if isinstance(done.reply_on, effects.ReadPosition):
            done = position_read(state, effects.PositionRead(done.reply_on, 32.0))
        state = done.state
        assert state[PlaybackState].track == track
    assert run(state, previous).rejected == Rejected("queue.no_previous")


def full_history(count: int = 2000) -> tuple[QueueState, State, State]:
    before = _queue(count)
    tried = trial(before)
    back = recover(tried)
    assert back[QueueState].items == before.items
    return before, tried, back


@pytest.mark.parametrize("count", (49, 50))
def test_a_failed_trial_keeps_every_track_and_video_after_recovery(count: int) -> None:
    before, tried, back = full_history(count)
    pending = tried[QueueState]
    assert type(pending.history) is tuple and type(pending.played) is tuple
    after = back[QueueState]
    assert after.played == before.played
    assert after.history == before.history


def test_previous_reaches_the_oldest_of_50_tracks_again_after_recovery() -> None:
    before, tried, back = full_history()
    _previous(tried, (*before.history[1:], SONG))
    assert back[QueueState].played == before.played
    _previous(back, before.history)
    same = replace(SIMILAR, ref=SONG.ref)
    queued = replace(before, items=(same, MINE), played=(*before.played[1:], SONG.ref))
    resumed = recover(trial(queued), replace(TRIAL, ref=SONG.ref))
    assert resumed[QueueState].items == queued.items
    assert resumed[QueueState].played == queued.played
    _previous(resumed, queued.history)


def test_a_real_advance_after_recovery_drops_only_the_oldest_track_and_video() -> None:
    before, _, back = full_history()
    moved = advance(back)
    assert moved is not None
    after = moved[0][QueueState]
    assert after.history == (*before.history[1:], SONG)
    assert after.played == (*before.played[1:], SONG.ref)


def test_a_video_already_last_stays_there_when_the_trial_fails_or_plays() -> None:
    before = QueueState((SIMILAR, NEAR), (SONG,), played=(NEAR.ref, SONG.ref))
    tried = trial(before)
    assert recover(tried)[QueueState].played == before.played
    started = _started(tried)[QueueState]
    assert started.history == (SONG, SONG)
    assert started.played == before.played
    skipped = advance(tried)
    assert skipped is not None
    assert skipped[0][QueueState].played == (*before.played, SIMILAR.ref)


def test_a_recommendation_that_plays_trims_both_lists() -> None:
    before = _queue(2000)
    tried = trial(before)
    pending = replace(
        tried[QueueState],
        history=(*before.history[1:], SONG),
        played=(*before.played[1:], SONG.ref),
        waiting=Waiting(SONG, 32.0, entry=SIMILAR),
    )
    assert encode(tried[QueueState]) == encode(pending)

    def check_history(state: State, history: tuple[Track, ...]) -> None:
        assert state[QueueState].history == history
        after = _started(state)[QueueState]
        assert after.history == history
        assert after.played == pending.played
        assert type(after.history) is tuple and type(after.played) is tuple
        assert after.waiting is None

    check_history(tried, pending.history)
    check_history(forget(tried, SIMILAR.ref), pending.history)
    *earlier, last = before.history[1:]
    check_history(forget(tried, last.ref), (*earlier, SONG))
    edited = change_copies(tried, lambda item: NEW if item.ref == last.ref else {})
    renamed = replace(last, title=NEW["title"])
    check_history(edited, (*earlier, renamed, SONG))
