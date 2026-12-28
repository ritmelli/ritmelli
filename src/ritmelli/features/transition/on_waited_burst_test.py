from dataclasses import replace

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_burst_ended import burst_ended
from ritmelli.features.transition.on_deck_changed_off_air_test import LOADING
from ritmelli.features.transition.on_deck_changed_test import ARMED, ONE_AGAIN, PLAN
from ritmelli.features.transition.on_deck_handed_over_test import THREE
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import ASKED, LOOKUP, TWO, WAIT
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_test import ENDED, PLAYING
from ritmelli.features.transition.ops.no_burst_test import BACK, CHANGED, WAITED
from ritmelli.features.transition.state import BurstEnded, NextChanged
from ritmelli.kernel import Outcome, Result, State
from ritmelli.sources.effects import ResolveFailed

DUE = PLAYING.put(QueueState((THREE, TWO)))
FINDING = replace(ASKED, burst=None)
LOOKUP_TWO = replace(LOOKUP, ref=TWO.ref)
REFUSED = ResolveFailed(LOOKUP, "refused")
FIRST = DUE.put(ASKED)


def finish(state: State, after: State | None = None) -> Outcome[Result]:
    [end] = waited(state, WAITED).events
    assert isinstance(end, BurstEnded) and end.of is WAIT
    assert end.feature == NextChanged.feature
    return burst_ended(after or state, end)


def test_expiry_checks_playback_and_the_queue_before_asking() -> None:
    deck = DUE[PlaybackState]
    for status in ("playing", "paused", "loading"):
        state = DUE.put(replace(deck, status=status))
        assert finish(state.put(CHANGED)) == Outcome(state.put(FINDING), (LOOKUP,))
    for held in (PlaybackState(), LOADING, replace(deck, repeat=True)):
        state = DUE.put(held)
        assert finish(state.put(CHANGED)) == Outcome(state)
    assert waited(BACK, ENDED) == Outcome(BACK)
    assert waited(DUE, WAITED) == Outcome(DUE)


def test_changes_seen_after_a_return_renew_the_wait_without_dropping_the_mix() -> None:
    for stage in ("planning", "armed"):
        kept = replace(ARMED, stage=stage, done=PLAN)
        back = DUE.put(QueueState((ONE_AGAIN, THREE))).put(kept)
        returned = back.put(replace(kept, burst="asked"))
        away = next_changed(returned, NextChanged())
        again = next_changed(away.state, NextChanged())
        assert away == again == Outcome(returned, (WAIT,))
        assert away.effects[0] is not again.effects[0]
        assert finish(returned) == Outcome(back)
        pending = replace(CHANGED, done=PLAN, armed=ARMED.armed)
        for state in (DUE, DUE.put(QueueState())):
            third = next_changed(again.state.put(state[QueueState]), NextChanged())
            assert third == Outcome(state.put(pending), (DropTransition(), WAIT))


def test_a_change_after_expiry_still_gets_a_full_wait() -> None:
    state = DUE.put(CHANGED)
    end = BurstEnded(WAIT, (THREE.qid, THREE.ref))
    assert waited(state, WAITED) == Outcome(state, events=(end,))
    assert burst_ended(DUE, end) == Outcome(DUE)
    assert burst_ended(state, BurstEnded(WAIT, None)) == Outcome(state)
    for items in ((), (replace(THREE, qid="q4"),), (replace(THREE, ref=TWO.ref),)):
        changed = state.put(QueueState(items))
        assert burst_ended(changed, end) == Outcome(changed)


def test_a_song_back_in_a_burst_reuses_only_a_lookup_still_running() -> None:
    assert finish(FIRST) == Outcome(DUE.put(FINDING))
    left = FIRST.put(QueueState((TWO, THREE)))
    failed = resolve_failed(left, REFUSED)
    assert next_changed(failed.state, NextChanged()).state == left.put(CHANGED)
    away = next_changed(left, NextChanged())
    swap = next_changed(away.state, NextChanged(swapped=True))
    assert swap == Outcome(away.state, (WAIT,))
    back = next_changed(away.state.put(DUE[QueueState]), NextChanged())
    assert away.effects == back.effects == (WAIT,)
    assert finish(away.state).effects == (LOOKUP_TWO,)
    assert finish(back.state) == Outcome(DUE.put(FINDING))
    for again in (replace(LOOKUP, attempt=2, until=15.0), None):
        failure = ResolveFailed(LOOKUP, "getaddrinfo failed", again)
        late = resolve_failed(back.state, failure)
        assert late == Outcome(DUE.put(CHANGED))
        assert finish(late.state).effects == (LOOKUP,)


def test_emptying_after_a_refusal_restarts_the_wait_for_a_refill() -> None:
    refused = resolve_failed(FIRST, REFUSED).state
    empty = next_changed(refused.put(QueueState()), NextChanged())
    assert empty == Outcome(DUE.put(QueueState()).put(CHANGED), (WAIT,))
    assert next_changed(FIRST.put(QueueState()), NextChanged()) == empty
    assert finish(empty.state) == Outcome(DUE.put(QueueState()))
    for state in (refused, empty.state):
        after = next_changed(state.put(QueueState((TWO,))), NextChanged())
        assert after.effects == (WAIT,)
        assert finish(after.state).effects == (LOOKUP_TWO,)
