from dataclasses import replace

import pytest

from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_next_changed_test import LOOKUP, NOW_FIRST, WAIT
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import TransitionState
from ritmelli.features.transition.upcoming_test import EARLY, PLAYING, WAITING
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.ports.clock.effects import Waited

WAITED = Waited(WAIT, "2026-01-01T00:00:01+00:00")
CHANGED = TransitionState(stage="finding", qid="q2", burst="changed")


@pytest.mark.parametrize(
    ("state", "after", "asked"),
    [
        (NOW_FIRST.put(CHANGED), TransitionState(stage="finding", qid="q3"), LOOKUP),
        (PLAYING.put(replace(WAITING, burst="changed")), WAITING, EARLY),
    ],
)
def test_the_end_of_a_burst_asks_once_for_the_first_entry_of_now(
    state: State, after: TransitionState, asked: Effect
) -> None:
    ended = waited(state, WAITED)
    assert ended == Outcome(state.put(after), effects=(asked,))
    assert waited(ended.state, WAITED) == Outcome(ended.state)


def test_the_end_of_a_wait_with_the_first_entry_already_asked_asks_nothing() -> None:
    state = NOW_FIRST.put(replace(CHANGED, qid="q3", burst="asked"))
    assert waited(state, WAITED) == Outcome(
        state.put(TransitionState(stage="finding", qid="q3"))
    )


def test_a_queue_emptied_in_a_burst_asks_nothing_at_its_end() -> None:
    state = State().put(QueueState())
    emptied = state.put(TransitionState(stage="due", burst="changed"))
    assert waited(emptied, WAITED) == Outcome(state.put(TransitionState(stage="due")))
