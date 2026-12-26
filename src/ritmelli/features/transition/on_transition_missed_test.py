from dataclasses import replace

from ritmelli.audio.effects import ArmTransition, TransitionMissed
from ritmelli.features.queue.state import Entry
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_transition_missed import transition_missed
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, State

MISSED = TransitionMissed(ArmTransition("q2"))
TWO = Armed(Entry("q2", "mock:two", "Two"), PLAN)


def test_a_missed_transition_lets_the_track_end_and_goes_idle() -> None:
    armed = TransitionState(coming=PLAN, stage="armed", qid="q2", armed=TWO)
    state = State().put(armed)
    idle = TransitionState()
    assert transition_missed(state, MISSED) == Outcome(state.put(idle))


def test_a_missed_transition_after_the_stage_moved_on_only_clears_the_arm() -> None:
    state = State().put(TransitionState(stage="finding", qid="q3", armed=TWO))
    finding = TransitionState(stage="finding", qid="q3")
    assert transition_missed(state, MISSED) == Outcome(state.put(finding))
    changed = replace(finding, burst="changed")
    held = state.put(replace(changed, armed=TWO))
    assert transition_missed(held, MISSED) == Outcome(state.put(changed))


def test_a_missed_transition_of_another_arm_does_nothing() -> None:
    three = Armed(Entry("q3", "mock:three", "Three"), PLAN)
    armed = TransitionState(coming=PLAN, stage="armed", qid="q3", armed=three)
    state = State().put(armed)
    assert transition_missed(state, MISSED) == Outcome(state)
