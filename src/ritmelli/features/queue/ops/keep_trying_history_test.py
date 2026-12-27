from dataclasses import replace

import pytest

from ritmelli.audio.effects import (
    DeckEnded,
    DeckStarted,
    LoadDeck,
    PositionRead,
    ReadPosition,
)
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
from ritmelli.features.queue.ops.advance import advance
from ritmelli.features.queue.ops.change_copies import change_copies
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.keep_trying_test import (
    AGAIN,
    DOWN,
    MINE,
    NEAR,
    NEW,
    SIMILAR,
)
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


def _trial(queue: QueueState, lookup: Resolve = TRIAL) -> State:
    playing = State().put(queue).put(PlaybackState(SONG, "playing"))
    dropped = deck_ended(playing, DeckEnded(DROPPED_LOAD, 1, 32.0))
    tried = resolve_failed(dropped.state, ResolveFailed(RESOLVE, DOWN))
    assert tried.effects == (lookup,)
    return tried.state


def _recovered(queue: QueueState) -> State:
    lookup = replace(TRIAL, ref=queue.items[0].ref)
    failed = resolve_failed(_trial(queue, lookup), ResolveFailed(lookup, DOWN))
    assert failed.effects == AGAIN
    elapsed = waited(failed.state, replace(ENDED, of=AGAIN[0]))
    assert elapsed.events == (StreamAsked(),)
    retry = stream_asked(elapsed.state, StreamAsked())
    assert retry.effects == (RESOLVE,)
    found = resolved(retry.state, Resolved(RESOLVE, DROPPED_LOAD.stream))
    load = found.reply_on
    assert isinstance(load, LoadDeck) and load.start == 32.0
    back = deck_started(found.state, DeckStarted(load, 2, load.start)).state
    assert back[PlaybackState].status == "playing"
    assert back[QueueState].items == queue.items
    return back


def _started(tried: State) -> QueueState:
    found = resolved(tried, Resolved(TRIAL, "memory:similar"))
    load = found.reply_on
    assert isinstance(load, LoadDeck)
    return deck_started(found.state, DeckStarted(load, 2, 0.0)).state[QueueState]


def _previous(state: State, history: tuple[Track, ...]) -> None:
    previous = Previous(track=True)
    for track in reversed(history):
        done = run(state, previous)
        if isinstance(done.reply_on, ReadPosition):
            done = position_read(state, PositionRead(done.reply_on, 32.0))
        state = done.state
        assert state[PlaybackState].track == track
    assert run(state, previous).rejected == Rejected("queue.no_previous")


def full_history() -> tuple[QueueState, State, State]:
    before = _queue(2000)
    return before, _trial(before), _recovered(before)


@pytest.mark.parametrize("count", (49, 50))
def test_a_failed_trial_keeps_every_track_and_video_after_recovery(count: int) -> None:
    before = _queue(count)
    if count == 49:
        pending = _trial(before)[QueueState]
        assert type(pending.history) is tuple and type(pending.played) is tuple
    after = _recovered(before)[QueueState]
    assert after.played == before.played
    assert after.history == before.history


def test_previous_reaches_the_oldest_of_50_tracks_again_after_recovery() -> None:
    before, tried, back = full_history()
    _previous(tried, (*before.history[1:], SONG))
    assert back[QueueState].played == before.played
    _previous(back, before.history)
    same = replace(SIMILAR, ref=SONG.ref)
    queued = replace(before, items=(same, MINE), played=(*before.played[1:], SONG.ref))
    resumed = _recovered(queued)
    assert resumed[QueueState].played == queued.played
    _previous(resumed, queued.history)


def test_a_real_advance_after_recovery_drops_only_the_oldest_track_and_video() -> None:
    before = _queue(2000)
    moved = advance(_recovered(before))
    assert moved is not None
    after = moved[0][QueueState]
    assert after.history == (*before.history[1:], SONG)
    assert after.played == (*before.played[1:], SONG.ref)


def test_a_video_already_last_stays_there_when_the_trial_fails_or_plays() -> None:
    before = QueueState((SIMILAR, NEAR), (SONG,), played=(NEAR.ref, SONG.ref))
    assert _recovered(before)[QueueState].played == before.played
    tried = _trial(before)
    started = _started(tried)
    assert started.history == (SONG, SONG)
    assert started.played == before.played
    skipped = advance(tried)
    assert skipped is not None
    assert skipped[0][QueueState].played == (*before.played, SIMILAR.ref)


def test_a_recommendation_that_plays_trims_both_lists() -> None:
    before = _queue(2000)
    tried = _trial(before)
    pending = replace(
        tried[QueueState],
        history=(*before.history[1:], SONG),
        played=(*before.played[1:], SONG.ref),
        waiting=Waiting(SONG, 32.0, entry=SIMILAR),
    )
    assert encode(tried[QueueState]) == encode(pending)

    def check_history(state: State, history: tuple[Track, ...]) -> None:
        assert state[QueueState].history == history
        after = _started(state)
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
