from dataclasses import replace

import pytest

from ritmelli.audio.effects import DropTransition
from ritmelli.features.transition.on_deck_changed_test import EMPTY_QUEUE
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import NOW_FIRST, WAIT
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_burst_test import CHANGED, WAITED
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Effect, Outcome, State

PLANNING = TransitionState(stage="planning", qid="q2", burst="asked")
DUE = TransitionState(stage="due", burst="changed")


@pytest.mark.parametrize(
    ("state", "after", "effects"),
    [
        (
            NOW_FIRST.put(PLANNING),
            TransitionState(stage="finding", qid="q3", burst="changed"),
            (DropTransition(), WAIT),
        ),
        (EMPTY_QUEUE.put(CHANGED), DUE, (WAIT,)),
        (State().put(PLANNING), DUE, (DropTransition(), WAIT)),
    ],
)
def test_a_change_during_the_wait_asks_nothing_and_starts_the_wait_again(
    state: State, after: TransitionState, effects: tuple[Effect, ...]
) -> None:
    assert next_changed(state, NextChanged()) == Outcome(
        state.put(after), effects=effects
    )
    for burst in ("asked", "changed"):
        state = state.put(replace(state[TransitionState], burst=burst))
        assert next_changed(state, NextChanged(swapped=True)) == Outcome(
            state.put(after), effects=effects
        )


def test_a_queue_emptied_in_a_burst_asks_nothing_at_its_end() -> None:
    ended = waited(EMPTY_QUEUE.put(DUE), WAITED)
    assert ended == Outcome(EMPTY_QUEUE.put(TransitionState(stage="due")))
