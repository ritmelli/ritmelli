from dataclasses import replace

import pytest

from ritmelli.audio.effects import DropTransition
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import (
    FINDING,
    NOW_FIRST,
    WAIT,
)
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.features.transition.upcoming_test import PLAYING, WAITING
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

ALBUM = "youtube:album000001"
SWAPPED = State().put(QueueState(items=(Entry("q3", ALBUM, "Song"),)))
CLIP_LOOKUP = Resolve("youtube:clip0000001", lane="transition.next")
LOOKUP = Resolve(ALBUM, lane="transition.next")


def test_the_album_track_is_looked_up_and_the_clip_stream_prepares_nothing() -> None:
    state = SWAPPED.put(replace(FINDING, burst=None))
    clip = Resolved(CLIP_LOOKUP, "memory:clip")
    for each in (state, state.put(replace(FINDING, burst="changed"))):
        assert resolved(each, clip) == Outcome(each)
    assert next_changed(state, NextChanged(swapped=True)) == Outcome(
        state.put(FINDING), effects=(LOOKUP, WAIT)
    )


def test_a_transition_armed_for_the_clip_is_dropped_for_the_album_track() -> None:
    state = SWAPPED.put(TransitionState(coming=PLAN, stage="armed", qid="q3"))
    assert next_changed(state, NextChanged(swapped=True)) == Outcome(
        state.put(FINDING), effects=(DropTransition(), LOOKUP, WAIT)
    )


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
        (
            PLAYING.put(replace(WAITING, burst="asked")),
            replace(WAITING, burst="changed"),
            (WAIT,),
        ),
    ],
)
def test_a_change_during_the_wait_asks_nothing_and_starts_the_wait_again(
    state: State, after: TransitionState, effects: tuple[Effect, ...]
) -> None:
    assert next_changed(state, NextChanged()) == Outcome(
        state.put(after), effects=effects
    )
