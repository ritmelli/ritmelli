from dataclasses import replace

import pytest

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.transition.on_deck_changed_off_air_test import LOADING
from ritmelli.features.transition.on_deck_changed_test import ONE
from ritmelli.features.transition.on_next_changed_test import (
    FINDING,
    LOOKUP,
    NOW_FIRST,
    WAIT,
)
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import TransitionState
from ritmelli.features.transition.upcoming_test import EARLY, FIRST, PLAYING, WAITING
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.ports.clock.effects import Waited

WAITED = Waited(WAIT, "2026-01-01T00:00:01+00:00")
CHANGED = TransitionState(stage="finding", qid="q2", burst="changed")
ON_AIR = PLAYING[PlaybackState]
PAUSED = PlaybackState(replace(ONE, duration=100.0), "paused")
STARVED = replace(ON_AIR, status="loading")
REPEATED = replace(ON_AIR, repeat=True)


@pytest.mark.parametrize(
    ("state", "after", "asked"),
    [
        (NOW_FIRST.put(CHANGED), TransitionState(stage="finding", qid="q3"), LOOKUP),
        (FIRST.put(replace(WAITING, burst="changed")), WAITING, EARLY),
    ],
)
def test_the_end_of_a_burst_asks_once_for_the_first_entry_of_now(
    state: State, after: TransitionState, asked: Effect
) -> None:
    for deck in (ON_AIR, PAUSED, STARVED):
        start = state.put(deck)
        ended = waited(start, WAITED)
        assert ended == Outcome(start.put(after), effects=(asked,))
        assert waited(ended.state, WAITED) == Outcome(ended.state)


@pytest.mark.parametrize(
    "state",
    [
        NOW_FIRST.put(ON_AIR).put(FINDING),
        NOW_FIRST.put(CHANGED),
        NOW_FIRST.put(LOADING).put(CHANGED),
        FIRST.put(REPEATED).put(replace(WAITING, burst="changed")),
    ],
    ids=["already asked", "deck stopped", "song on its way", "repeat on"],
)
def test_the_end_of_a_wait_with_nothing_left_to_ask_asks_nothing(state: State) -> None:
    ended = replace(state[TransitionState], burst=None)
    assert waited(state, WAITED) == Outcome(state.put(ended))
