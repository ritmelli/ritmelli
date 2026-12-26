from dataclasses import replace

import pytest

from ritmelli.audio.effects import (
    ArmTransition,
    DropTransition,
    LoadDeck,
    PrepareTransition,
    TransitionPlanned,
)
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_resolved_test import FINDING, FOUND, QUEUE
from ritmelli.features.transition.on_transition_planned import transition_planned
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, State

LOAD = LoadDeck("memory:two", 0.0, False, None)
PLANNED = TransitionPlanned(PrepareTransition(LOAD, lane="transition.plan"), PLAN)
TWO = Entry("q2", "mock:two", "Two")
THREE = Entry("q3", "mock:three", "Three")
PLANNING = TransitionState(stage="planning", qid="q2")
DROPPED = (DropTransition(),)


def test_the_plan_for_the_first_entry_arms_it_and_the_entry_stays_queued() -> None:
    state = State().put(QueueState(items=(TWO, THREE))).put(PLANNING)
    armed = Armed(TWO, PLAN)
    kept = TransitionState(coming=PLAN, stage="armed", qid="q2", armed=armed)
    assert transition_planned(state, PLANNED) == Outcome(
        state.put(kept), effects=(ArmTransition("q2"),)
    )


@pytest.mark.parametrize("items", [(), (THREE, TWO)])
def test_a_plan_for_an_entry_that_is_no_longer_first_is_dropped(
    items: tuple[Entry, ...],
) -> None:
    state = State().put(QueueState(items=items)).put(PLANNING)
    assert transition_planned(state, PLANNED) == Outcome(state, effects=DROPPED)


def test_a_plan_that_comes_after_the_transition_left_planning_is_dropped() -> None:
    finding = TransitionState(stage="finding", qid="q2")
    for left in (finding, replace(finding, burst="changed")):
        state = State().put(QueueState(items=(TWO,))).put(left)
        assert transition_planned(state, PLANNED) == Outcome(state, effects=DROPPED)


def test_a_burst_goes_on_until_its_wait_ends_with_the_mix_already_armed() -> None:
    for burst in ("asked", "changed"):
        state = State().put(QUEUE).put(replace(FINDING, burst=burst))
        planning = resolved(state, FOUND).state
        assert planning[TransitionState] == replace(PLANNING, burst="asked")
        armed = transition_planned(planning, PLANNED).state[TransitionState]
        assert (armed.stage, armed.burst) == ("armed", "asked")
