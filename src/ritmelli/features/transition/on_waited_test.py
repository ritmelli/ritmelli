from dataclasses import replace

import pytest

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.on_next_changed_test import (
    FINDING,
    LOOKUP,
    NOW_FIRST,
    WAIT,
)
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import TransitionState
from ritmelli.features.transition.upcoming_test import EARLY, PLAYING, WAITING
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.ports.clock.effects import Waited

WAITED = Waited(WAIT, "2026-01-01T00:00:01+00:00")
CHANGED = TransitionState(stage="finding", qid="q2", burst="changed")
MANUAL = NOW_FIRST.put(PLAYING[PlaybackState])


@pytest.mark.parametrize(
    ("state", "after", "asked"),
    [
        (MANUAL.put(CHANGED), TransitionState(stage="finding", qid="q3"), LOOKUP),
        (PLAYING.put(replace(WAITING, burst="changed")), WAITING, EARLY),
    ],
)
def test_the_end_of_a_burst_asks_once_for_the_first_entry_of_now(
    state: State, after: TransitionState, asked: Effect
) -> None:
    ended = waited(state, WAITED)
    assert ended == Outcome(state.put(after), effects=(asked,))
    assert waited(ended.state, WAITED) == Outcome(ended.state)


@pytest.mark.parametrize(
    "state",
    [MANUAL.put(FINDING), NOW_FIRST.put(CHANGED)],
    ids=["already asked", "deck stopped"],
)
def test_the_end_of_a_wait_with_nothing_left_to_ask_asks_nothing(state: State) -> None:
    ended = replace(state[TransitionState], burst=None)
    assert waited(state, WAITED) == Outcome(state.put(ended))
