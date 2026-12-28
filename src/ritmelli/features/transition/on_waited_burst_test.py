from dataclasses import replace

from ritmelli.features.transition import on_resolved_test as stream
from ritmelli.features.transition import on_transition_planned_test as plan
from ritmelli.features.transition import on_waited_test as retry
from ritmelli.features.transition import upcoming_test as upcoming
from ritmelli.features.transition.on_burst_ended import burst_ended
from ritmelli.features.transition.on_deck_changed_off_air_test import LOADING
from ritmelli.features.transition.on_next_changed_swap_test import FINDING, next_changed
from ritmelli.features.transition.on_next_changed_test import ASKED, LOOKUP, TWO, WAIT
from ritmelli.features.transition.ops.no_burst_test import CHANGED, WAITED, finish, told
from ritmelli.features.transition.state import BurstEnded, NextChanged
from ritmelli.kernel import Outcome
from ritmelli.storage.effects import FindAudio

DUE = retry.PLAYING.put(plan.QueueState((plan.THREE, TWO)))
OTHER = plan.QueueState((TWO, plan.THREE))
LOOKUP_TWO = replace(LOOKUP, ref=TWO.ref)
REFUSED = replace(retry.OFFLINE, of=LOOKUP, reason="refused")
FIRST = DUE.put(ASKED)
SWAP = NextChanged(swapped=True)


def test_expiry_checks_playback_and_the_queue_before_asking() -> None:
    deck = DUE[retry.PlaybackState]
    state = DUE.put(CHANGED)
    for status in ("playing", "paused", "loading"):
        active = state.put(replace(deck, status=status))
        assert finish(active) == Outcome(active.put(FINDING), (LOOKUP,))
    shelf = state.put(plan.QueueState((replace(plan.THREE, ref="shelf:r5"),)))
    song = replace(LOOKUP, ref=upcoming.EARLY.ref, similar=True, on_air=retry.ONE.ref)
    assert finish(shelf).effects == (FindAudio("r5", lane="transition.next"),)
    assert finish(upcoming.PLAYING.put(CHANGED)).effects == (song,)
    for held in (retry.PlaybackState(), LOADING, replace(deck, repeat=True)):
        assert finish(state.put(held)) == Outcome(DUE.put(held))
    assert retry.waited(DUE, WAITED) == Outcome(DUE)
    for burst in ("asked", "changed"):
        pending = retry.PLAYING.put(replace(CHANGED, burst=burst))
        assert retry.waited(pending, retry.ENDED) == Outcome(pending)
    assert burst_ended(DUE, BurstEnded(WAIT, DUE[plan.QueueState])) == Outcome(DUE)
    other_id, other_ref = replace(plan.THREE, qid="q4"), replace(TWO, qid="q3")
    for items in (state[plan.QueueState].items, (), (other_id,), (other_ref,)):
        changed = state.put(plan.QueueState(items))
        assert finish(state, changed) == retry.waited(changed, WAITED)


def test_changes_seen_after_a_return_keep_only_a_live_plan_or_arm() -> None:
    previous = plan.Armed(upcoming.SIMILAR, plan.PLAN)
    planning = replace(plan.PLANNING, burst="asked", done=plan.PLAN, armed=previous)
    start = DUE.put(plan.QueueState((TWO, upcoming.SIMILAR))).put(planning)
    armed = plan.transition_planned(start, plan.PLANNED)
    assert armed.effects == (plan.ArmTransition("q2"),)
    for live in (start, armed.state):
        kept = live[plan.TransitionState]
        assert finish(told(live)) == Outcome(live.put(replace(kept, burst=None)))
        assert next_changed(live, SWAP) == Outcome(live, (WAIT,))
        pending = replace(CHANGED, done=plan.PLAN, armed=kept.armed)
        for state in (DUE, DUE.put(plan.QueueState())):
            third = next_changed(live.put(state[plan.QueueState]), NextChanged())
            assert third == Outcome(state.put(pending), (plan.DropTransition(), WAIT))
    drop = plan.transition_planned(start.put(DUE[plan.QueueState]), plan.PLANNED)
    due = replace(planning, stage="due", qid=None)
    assert drop == Outcome(DUE.put(due), plan.DROPPED)
    assert finish(told(drop.state.put(OTHER))).effects == (LOOKUP_TWO,)


def test_a_song_back_in_a_burst_reuses_only_a_lookup_still_running() -> None:
    ended = finish(FIRST)
    left = FIRST.put(OTHER)
    assert told(retry.resolve_failed(left, REFUSED).state) == left.put(CHANGED)
    assert finish(told(left)).effects == (LOOKUP_TWO,)
    assert next_changed(ended.state, SWAP) == ended
    failure = replace(retry.OFFLINE, of=LOOKUP)
    again = replace(LOOKUP, attempt=2, until=15.0)
    found = stream.Resolved(LOOKUP, "memory:three")
    for front in (left, FIRST):
        swapped = told(front, swapped=True)
        back = next_changed(swapped.put(DUE[plan.QueueState]), NextChanged())
        assert back.effects == (WAIT,)
        assert finish(back.state) == ended == Outcome(DUE.put(FINDING))
        ready = stream.resolved(back.state, found)
        assert ready.effects == (stream.prepared(found.stream, None),)
        for failed in (REFUSED, failure, replace(failure, again=again)):
            late = retry.resolve_failed(back.state, failed)
            assert late == Outcome(DUE.put(CHANGED))
            assert finish(late.state).effects == (LOOKUP,)
    offline = retry.resolve_failed(ended.state.put(OTHER), failure)
    assert told(offline.state.put(DUE[plan.QueueState]), LOOKUP) == FIRST
    refused = retry.resolve_failed(FIRST, REFUSED).state
    empty = next_changed(refused.put(plan.QueueState()), NextChanged())
    assert empty == Outcome(DUE.put(plan.QueueState()).put(CHANGED), (WAIT,))
    assert next_changed(FIRST.put(plan.QueueState()), NextChanged()) == empty
    assert finish(empty.state) == Outcome(DUE.put(plan.QueueState()))
    for state in (refused, empty.state):
        assert finish(told(state.put(OTHER))).effects == (LOOKUP_TWO,)
