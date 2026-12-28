import pytest

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_resolve_failed_again_test import (
    MOVED_AFTER,
    SIMILAR,
)
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve

TWO = Entry("q2", "mock:two", "Two")
NOW_FIRST = State().put(QueueState(items=(Entry("q3", "mock:three", "Three"), TWO)))
LOOKUP = Resolve("mock:three", lane="transition.next")
FINDING = TransitionState(stage="finding", qid="q3")


@pytest.mark.parametrize(
    "before", [TransitionState(stage="due"), TransitionState(stage="finding", qid="q2")]
)
def test_the_new_first_entry_is_looked_up_with_nothing_to_drop(
    before: TransitionState,
) -> None:
    state = NOW_FIRST.put(before)
    assert next_changed(state, NextChanged()) == Outcome(
        state.put(FINDING), effects=(LOOKUP,)
    )


def test_a_transition_being_planned_is_dropped_only_for_another_first_entry() -> None:
    state = NOW_FIRST.put(TransitionState(stage="planning", qid="q2"))
    assert next_changed(state, NextChanged()) == Outcome(
        state.put(FINDING), effects=(DropTransition(), LOOKUP)
    )
    same = NOW_FIRST.put(TransitionState(stage="planning", qid="q3"))
    assert next_changed(same, NextChanged()) == Outcome(same)


def test_an_emptied_queue_drops_the_plan_coming_and_keeps_what_was_armed() -> None:
    armed = Armed(TWO, PLAN)
    state = State().put(
        TransitionState(coming=PLAN, stage="armed", qid="q2", armed=armed)
    )
    assert next_changed(state, NextChanged()) == Outcome(
        state.put(TransitionState(stage="due", armed=armed)),
        effects=(DropTransition(),),
    )


def test_a_change_during_the_overlap_waits_for_the_end_of_the_splice() -> None:
    overlap = TransitionState(done=PLAN, stage="overlap", armed=Armed(TWO, PLAN))
    state = NOW_FIRST.put(overlap)
    assert next_changed(state, NextChanged()) == Outcome(state)


def test_a_similar_track_is_prepared_before_the_deck_needs_it() -> None:
    head = Entry("q1", "youtube:abcdefghijk", "One", similar=True)
    start = State().put(QueueState(items=(head,))).put(TransitionState(stage="due"))
    now = Track("youtube:aaaaaaaaaaa", "Now", similar=True)
    found = next_changed(start.put(PlaybackState(now, "playing")), NextChanged())
    lookup = Resolve(head.ref, lane="transition.next", similar=True, on_air=now.ref)
    assert found.effects == (lookup,)
    assert next_changed(start, NextChanged()).effects == (
        Resolve(head.ref, lane="transition.next", similar=True),
    )
    manual = NOW_FIRST.put(PlaybackState(now, "playing")).put(start[TransitionState])
    assert next_changed(manual, NextChanged()).effects == (LOOKUP,)
    paused = manual.put(PlaybackState(now, "paused"))
    assert next_changed(paused, NextChanged()).effects == (LOOKUP,)
    q20 = SIMILAR
    q21 = MOVED_AFTER
    armed = TransitionState(stage="armed", qid=q20.qid, armed=Armed(q20, PLAN))
    moved = (
        State()
        .put(PlaybackState(now, "paused"))
        .put(QueueState(items=(q21, q20)))
        .put(armed)
    )
    assert next_changed(moved, NextChanged()).effects == (
        DropTransition(),
        Resolve(q21.ref, lane="transition.next", similar=True, on_air=now.ref),
    )
    moved_due = State().put(PlaybackState(now, "paused")).put(
        QueueState(items=(q21, q20))
    ).put(TransitionState(stage="due", qid=q20.qid))
    assert next_changed(moved_due, NextChanged()).effects[0].ref == q21.ref
