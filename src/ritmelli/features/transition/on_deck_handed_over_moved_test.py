from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_handed_over import deck_handed_over
from ritmelli.features.transition.on_deck_handed_over_test import (
    HANDED,
    ONE,
    PLAN,
    SIMILAR,
    THREE,
    TWO,
)
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import State


def test_a_moved_similar_entry_stays_between_two_chosen_when_the_first_comes_in() -> (
    None
):
    moved = replace(SIMILAR, qid="q5", pinned=True)
    armed = TransitionState(stage="armed", qid="q2", armed=Armed(TWO, PLAN))
    state = State().put(PlaybackState(ONE, "playing")).put(armed)
    state = state.put(QueueState(items=(TWO, moved, THREE, SIMILAR)))
    done = deck_handed_over(state, HANDED).state
    assert done[QueueState].items == (moved, THREE)
