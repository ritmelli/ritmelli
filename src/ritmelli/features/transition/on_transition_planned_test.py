from dataclasses import replace

import pytest

from ritmelli.audio.effects import (
    ArmTransition,
    DropTransition,
    LoadDeck,
    PrepareTransition,
    TransitionPlanned,
)
from ritmelli.features.autoplay.state import AlbumTracksAsked, AutoplayState
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_test import PLAN
from ritmelli.features.transition.on_transition_planned import transition_planned
from ritmelli.features.transition.ops.given_up import given_up
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import FindAlbumTrack, Hit, Similar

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
def test_a_plan_for_an_entry_that_is_no_longer_first_is_dropped_with_its_stage(
    items: tuple[Entry, ...],
) -> None:
    state = State().put(QueueState(items=items)).put(PLANNING)
    due = state.put(TransitionState(stage="due"))
    assert transition_planned(state, PLANNED) == Outcome(due, effects=DROPPED)


def test_a_plan_that_comes_after_the_transition_left_planning_is_dropped() -> None:
    finding = TransitionState(stage="finding", qid="q2")
    state = State().put(QueueState(items=(TWO,))).put(finding)
    assert transition_planned(state, PLANNED) == Outcome(state, effects=DROPPED)


def test_a_dropped_plan_asks_for_the_album_tracks_the_new_order_wants() -> None:
    hit = Hit("youtube:similar0002", "Four", 200.0, None, None)
    queued = State().put(QueueState(items=(THREE, TWO))).put(PLANNING)
    state = queued.put(AutoplayState(found=(Similar(hit, "video"),)))
    asked = (AlbumTracksAsked((FindAlbumTrack(hit, "video"),)),)
    left = replace(given_up(state, "planning"), effects=DROPPED, events=asked)
    assert transition_planned(state, PLANNED) == left
