from dataclasses import replace

import pytest

from ritmelli.audio.effects import DropTransition
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import NOW_FIRST, WAIT
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.features.transition.upcoming_test import PLAYING, SHELF, WAITING
from ritmelli.kernel import Effect, Outcome, State

PLANNING = TransitionState(stage="planning", qid="q2", burst="asked")
DUE = TransitionState(stage="due", burst="changed")
ASKED = replace(WAITING, burst="asked")
LATER = replace(WAITING, burst="changed")


@pytest.mark.parametrize(
    ("state", "after", "effects"),
    [
        (
            NOW_FIRST.put(TransitionState(stage="planning", qid="q2", burst="asked")),
            TransitionState(stage="finding", qid="q3", burst="changed"),
            (DropTransition(), WAIT),
        ),
        (
            State()
            .put(QueueState())
            .put(TransitionState(stage="finding", qid="q2", burst="changed")),
            TransitionState(stage="due", burst="changed"),
            (WAIT,),
        ),
        (State().put(PLANNING), DUE, (DropTransition(), WAIT)),
        (PLAYING.put(ASKED), LATER, (WAIT,)),
        (SHELF.put(ASKED), LATER, (WAIT,)),
        (PLAYING.put(QueueState()).put(LATER), LATER, (WAIT,)),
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
