from dataclasses import replace

import pytest

from ritmelli.audio import effects
from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_ended import deck_ended
from ritmelli.features.queue.on_deck_ended_test import DROPPED_LOAD
from ritmelli.features.queue.on_deck_started import deck_started
from ritmelli.features.queue.on_position_read import position_read
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_stream_asked import stream_asked
from ritmelli.features.queue.ops import keep_trying_test as retry
from ritmelli.features.queue.ops.change_copies import change_copies
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.keep_trying import keep_trying
from ritmelli.features.queue.ops.keep_trying_test import MINE, NEAR, NEW, SIMILAR
from ritmelli.features.queue.ops.retire import HISTORY, PLAYED
from ritmelli.features.queue.ops.retry_test import DROPPED, RESOLVE
from ritmelli.features.queue.previous import Previous
from ritmelli.features.queue.skip import Skip
from ritmelli.features.queue.state import QueueState, StreamAsked, Waiting
from ritmelli.kernel import Rejected, State
from ritmelli.kernel.codec import encode
from ritmelli.sources.effects import ResolveFailed
from ritmelli.testing import run

SONG = replace(DROPPED, duration=210.0)


def trial(queue: QueueState) -> State:
    playing = State().put(queue).put(PlaybackState(SONG, "playing"))
    dropped = deck_ended(playing, effects.DeckEnded(DROPPED_LOAD, 1, 32.0))
    tried = keep_trying(dropped.state, retry.DOWN)
    lookup = replace(RESOLVE, ref=queue.items[0].ref, similar=True)
    assert tried and tried.effects == (lookup,)
    return tried.state


def recover(tried: State) -> State:
    track = tried[PlaybackState].track
    assert track
    failure = ResolveFailed(replace(RESOLVE, ref=track.ref, similar=True), retry.DOWN)
    failed = resolve_failed(tried, failure)
    assert failed and failed.effects == retry.AGAIN
    asked = stream_asked(order_by_tempo(failed.state).state, StreamAsked())
    assert asked.effects == (RESOLVE,)
    return _started(asked.state, 32.0)


def _started(state: State, start: float = 0.0) -> State:
    assert state[PlaybackState].anchor == Anchor(0, start)
    return deck_started(state, effects.DeckStarted(DROPPED_LOAD, 2, start)).state


def _previous(state: State, history: tuple[Track, ...]) -> None:
    for track in reversed(history):
        done = run(state, Previous(track=True))
        if isinstance(done.reply_on, effects.ReadPosition):
            done = position_read(state, effects.PositionRead(done.reply_on, 32.0))
        state = done.state
        assert state[PlaybackState].track == track
    assert run(state, Previous(track=True)).rejected == Rejected("queue.no_previous")


def full_history(count: int = int(PLAYED)) -> tuple[QueueState, State]:
    played = tuple(f"youtube:{n:011d}" for n in range(count))
    history = tuple(Track(ref, ref) for ref in played[-int(HISTORY) :])
    before = QueueState((SIMILAR, NEAR), history, played=played, next_qid=6)
    return before, trial(before)


@pytest.mark.parametrize("count", (int(HISTORY) - 1, int(HISTORY), int(PLAYED)))
def test_previous_and_skip_use_the_original_history_after_recovery(count: int) -> None:
    before, tried = full_history(count)
    history = (*before.history, SONG)[-int(HISTORY) :]
    _previous(tried, history)
    back = recover(tried)
    assert back[QueueState] == replace(before, retrying=SONG.ref)
    _previous(back, before.history)
    after = run(back, Skip()).state[QueueState]
    played = (*before.played, SONG.ref)[-int(PLAYED) :]
    assert (after.history, after.played) == (history, played)
    same = replace(SIMILAR, ref=SONG.ref)
    queued = replace(before, items=(same, MINE), played=(*before.played[1:], SONG.ref))
    resumed = recover(trial(queued))
    assert resumed[QueueState] == replace(queued, retrying=SONG.ref)
    _previous(resumed, queued.history)


def test_a_video_already_last_stays_there_when_the_trial_fails_or_plays() -> None:
    before = QueueState((SIMILAR, NEAR), (SONG,), played=(NEAR.ref, SONG.ref))
    tried = trial(before)
    assert recover(tried)[QueueState].played == before.played
    started = _started(tried)[QueueState]
    assert started.history == (SONG, SONG) and started.played == before.played
    assert run(tried, Skip()).state[QueueState].played == (*before.played, SIMILAR.ref)


def test_a_recommendation_that_plays_trims_both_lists() -> None:
    before, tried = full_history()
    pending = tried[QueueState]
    waiting = Waiting(SONG, 32.0, entry=SIMILAR)
    assert encode(pending) == encode(replace(pending, waiting=waiting))

    def check_history(state: State, history: tuple[Track, ...]) -> None:
        live, queue = state[QueueState], _started(state)[QueueState]
        assert queue != live and queue == replace(live, waiting=None)
        assert queue.history == history
        assert queue.played == (*before.played[1:], SONG.ref)
        assert type(queue.history) is tuple and type(queue.played) is tuple

    check_history(tried, (*before.history[1:], SONG))
    check_history(forget(tried, SIMILAR.ref), pending.history)
    *earlier, last = before.history[1:]
    check_history(forget(tried, last.ref), (*earlier, SONG))
    edited = change_copies(tried, lambda item: NEW if item.ref == last.ref else {})
    check_history(edited, (*earlier, replace(last, title=NEW["title"]), SONG))
