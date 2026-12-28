from dataclasses import replace
from typing import Literal

import pytest

from ritmelli.audio.effects import ArmTransition, MarkDeck, TransitionEnded
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.transition.on_deck_changed_overlap_test import (
    OVERLAP,
    TWO_ARMED,
)
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_transition_ended import transition_ended
from ritmelli.features.transition.on_transition_missed import transition_missed
from ritmelli.features.transition.on_transition_missed_test import MISSED
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State

TWO = Track("mock:two", "Two", 300.0)
ARMED = ArmTransition("q2")
HANDED = Anchor(4800, 0.1)
ENDED = TransitionEnded(ARMED, 120000, 24.0, True)
MARK = MarkDeck(120.0, lane="transition.mark")


def test_a_whole_splice_anchors_the_track_on_air_at_its_end_and_marks_it() -> None:
    state = State().put(PlaybackState(TWO, "playing", anchor=HANDED)).put(OVERLAP)
    there = PlaybackState(TWO, "playing", anchor=Anchor(120000, 24.0))
    waiting = TransitionState(done=PLAN, stage="waiting")
    assert transition_ended(state, ENDED) == Outcome(
        state.put(there).put(waiting), effects=(MARK,)
    )


def test_a_splice_cut_by_a_jump_keeps_the_anchor_of_the_jump_and_marks() -> None:
    jumped = PlaybackState(TWO, "playing", anchor=Anchor(96000, 60.0))
    state = State().put(jumped).put(replace(OVERLAP, done=None))
    cut = TransitionEnded(ARMED, 96000, 31.5, False)
    assert transition_ended(state, cut) == Outcome(
        state.put(TransitionState(stage="waiting")), effects=(MARK,)
    )


@pytest.mark.parametrize(
    ("deck", "stage", "event"),
    [
        (
            PlaybackState(Track("mock:one", "One", 300.0), "playing"),
            "waiting",
            replace(ENDED, seconds=0.0, whole=False),
        ),
        (PlaybackState(Track("mock:three", "Three"), "loading"), "idle", ENDED),
    ],
)
def test_out_of_the_overlap_only_the_armed_transition_leaves(
    deck: PlaybackState, stage: Literal["waiting", "idle"], event: TransitionEnded
) -> None:
    left = TransitionState(done=PLAN, stage=stage, armed=TWO_ARMED)
    state = State().put(deck).put(left)
    assert transition_ended(state, event) == Outcome(
        state.put(replace(left, armed=None))
    )
    changed = replace(left, stage="finding", qid="q3", burst="changed")
    cleared = state.put(replace(changed, armed=None))
    assert transition_ended(state.put(changed), event) == Outcome(cleared)
    assert transition_missed(state.put(changed), MISSED) == Outcome(cleared)


def test_with_repeat_on_in_the_overlap_the_end_anchors_and_leaves_it_idle() -> None:
    looping = PlaybackState(TWO, "playing", repeat=True, anchor=HANDED)
    state = State().put(looping).put(OVERLAP)
    there = replace(looping, anchor=Anchor(120000, 24.0))
    assert transition_ended(state, ENDED) == Outcome(
        state.put(there).put(TransitionState(done=PLAN))
    )


def test_the_end_of_another_transition_changes_nothing() -> None:
    state = State().put(PlaybackState(TWO, "playing", anchor=HANDED)).put(OVERLAP)
    other = replace(ENDED, of=ArmTransition("q1"))
    assert transition_ended(state, other) == Outcome(state)
