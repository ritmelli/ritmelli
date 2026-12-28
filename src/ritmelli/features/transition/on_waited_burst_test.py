from dataclasses import replace

from ritmelli.audio.effects import ArmTransition, DropTransition
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition import on_transition_planned_test as plan
from ritmelli.features.transition import on_waited_test as retry
from ritmelli.features.transition import upcoming_test as upcoming
from ritmelli.features.transition.on_burst_ended import burst_ended
from ritmelli.features.transition.on_deck_changed_off_air_test import LOADING
from ritmelli.features.transition.on_deck_changed_test import ARMED, PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_swap_test import FINDING
from ritmelli.features.transition.on_next_changed_test import ASKED, LOOKUP, TWO, WAIT
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.ops.no_burst_test import CHANGED, WAITED, finish, told
from ritmelli.features.transition.state import BurstEnded, NextChanged, TransitionState
from ritmelli.kernel import Outcome
from ritmelli.storage.effects import FindAudio

DUE = retry.PLAYING.put(QueueState((plan.THREE, TWO)))
OTHER = QueueState((TWO, plan.THREE))
LOOKUP_TWO = replace(LOOKUP, ref=TWO.ref)
REFUSED = replace(retry.OFFLINE, of=LOOKUP, reason="refused")
FIRST = DUE.put(ASKED)


def test_expiry_checks_playback_and_the_queue_before_asking() -> None:
    deck = DUE[PlaybackState]
    state = DUE.put(CHANGED)
    for status in ("playing", "paused", "loading"):
        active = state.put(replace(deck, status=status))
        assert finish(active) == Outcome(active.put(FINDING), (LOOKUP,))
    shelf = state.put(QueueState((replace(plan.THREE, ref="shelf:r5"),)))
    song = replace(LOOKUP, ref=upcoming.EARLY.ref, similar=True, on_air=retry.ONE.ref)
    assert finish(shelf).effects == (FindAudio("r5", lane="transition.next"),)
    assert finish(upcoming.PLAYING.put(CHANGED)).effects == (song,)
    for held in (PlaybackState(), LOADING, replace(deck, repeat=True)):
        assert finish(state.put(held)) == Outcome(DUE.put(held))
    assert waited(DUE, WAITED) == Outcome(DUE)
    back = retry.PLAYING.put(CHANGED)
    assert waited(back, retry.ENDED) == Outcome(back)
    back = state.put(OTHER).put(replace(state[QueueState]))
    assert finish(state, back) == waited(back, WAITED)
    again = told(back).put(OTHER)
    assert next_changed(again, NextChanged()).effects == (WAIT,)
    assert burst_ended(DUE, BurstEnded(WAIT, DUE[QueueState])) == Outcome(DUE)
    for first in (None, replace(plan.THREE, qid="q4"), replace(TWO, qid="q3")):
        changed = state.put(QueueState((first,) if first else ()))
        assert finish(state, changed) == waited(changed, WAITED)


def test_changes_seen_after_a_return_keep_only_a_live_plan_or_arm() -> None:
    planning = replace(plan.PLANNING, burst="asked", done=PLAN, armed=ARMED.armed)
    start = DUE.put(OTHER).put(planning)
    armed = plan.transition_planned(start, plan.PLANNED)
    assert armed.effects == (ArmTransition("q2"),)
    for returned in (start, armed.state):
        kept = returned[TransitionState]
        assert told(returned) == returned
        assert finish(returned) == Outcome(returned.put(replace(kept, burst=None)))
        pending = replace(CHANGED, done=PLAN, armed=kept.armed)
        for state in (DUE, DUE.put(QueueState())):
            third = next_changed(returned.put(state[QueueState]), NextChanged())
            assert third == Outcome(state.put(pending), (DropTransition(), WAIT))
    drop = plan.transition_planned(start.put(DUE[QueueState]), plan.PLANNED)
    due = replace(planning, stage="due", qid=None)
    assert drop == Outcome(DUE.put(due), (DropTransition(),))
    assert finish(told(drop.state.put(OTHER))).effects == (LOOKUP_TWO,)


def test_a_song_back_in_a_burst_reuses_only_a_lookup_still_running() -> None:
    ended = finish(FIRST)
    left = FIRST.put(OTHER)
    failed = resolve_failed(left, REFUSED)
    assert next_changed(failed.state, NextChanged()).state == left.put(CHANGED)
    away = next_changed(left, NextChanged())
    swap = next_changed(away.state, NextChanged(swapped=True))
    assert swap == Outcome(away.state, (WAIT,))
    back = next_changed(away.state.put(DUE[QueueState]), NextChanged())
    assert away.effects == back.effects == (WAIT,)
    assert finish(away.state).effects == (LOOKUP_TWO,)
    assert finish(back.state) == ended == Outcome(DUE.put(FINDING))
    failure = replace(retry.OFFLINE, of=LOOKUP)
    for again in (replace(LOOKUP, attempt=2, until=15.0), None):
        late = resolve_failed(back.state, replace(failure, again=again))
        assert late == Outcome(DUE.put(CHANGED))
        assert finish(late.state).effects == (LOOKUP,)
    offline = resolve_failed(ended.state.put(OTHER), failure)
    assert told(offline.state.put(DUE[QueueState]), LOOKUP) == FIRST
    refused = resolve_failed(FIRST, REFUSED).state
    empty = next_changed(refused.put(QueueState()), NextChanged())
    assert empty == Outcome(DUE.put(QueueState()).put(CHANGED), (WAIT,))
    assert next_changed(FIRST.put(QueueState()), NextChanged()) == empty
    assert finish(empty.state) == Outcome(DUE.put(QueueState()))
    for state in (refused, empty.state):
        after = next_changed(state.put(QueueState((TWO,))), NextChanged())
        assert after.effects == (WAIT,)
        assert finish(after.state).effects == (LOOKUP_TWO,)
