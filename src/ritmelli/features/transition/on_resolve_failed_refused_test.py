from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, SimilarAsked
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_changed_off_air_test import LOADING
from ritmelli.features.transition.on_deck_changed_test import ONE, PLAN
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolve_failed_again_test import (
    AFTER,
    AGAIN,
    CHOSEN,
    LOOKUP,
    ON_AIR,
    REFUSED,
    SIMILAR,
)
from ritmelli.features.transition.state import PassedOver, TransitionState
from ritmelli.kernel import Outcome

FINDING = TransitionState(done=PLAN, stage="finding", qid="q20", burst="asked")
DUE = replace(FINDING, stage="due", qid=None)


def test_a_refused_similar_song_leaves_and_the_one_behind_it_is_looked_up() -> None:
    queue = QueueState(items=(SIMILAR, AFTER), shuffle=True, built_order=("q20", "q21"))
    state = ON_AIR.put(queue).put(FINDING)
    found = replace(FINDING, qid="q21", passed=PassedOver(ONE.ref, 1))
    left = state.put(replace(queue, items=(AFTER,), built_order=("q21",))).put(found)
    lookup = replace(LOOKUP, ref=AFTER.ref, similar=True, on_air=ONE.ref)
    assert resolve_failed(state, REFUSED) == Outcome(
        left.put(AutoplayState(refused=(SIMILAR.ref,))),
        effects=(lookup,),
        events=(SimilarAsked(),),
    )


def test_two_songs_leave_during_one_song_and_the_third_is_tried_again() -> None:
    items = tuple(
        Entry(f"q2{n}", f"youtube:similar000{n}", "", similar=True) for n in range(4)
    )
    state = ON_AIR.put(QueueState(items=items)).put(FINDING)
    for entry in items[:2]:
        refused = replace(REFUSED, of=replace(LOOKUP, ref=entry.ref))
        state = resolve_failed(state, refused).state
    refused = replace(REFUSED, of=replace(LOOKUP, ref=items[2].ref))
    third = resolve_failed(state, refused)
    assert third.state[QueueState].items == items[2:]
    assert third.state[TransitionState] == replace(DUE, passed=PassedOver(ONE.ref, 2))
    again = f"transition.again:mock:one q22 {items[2].ref}"
    assert third.effects == (replace(AGAIN, lane=again),)


def test_a_song_a_person_chose_or_moved_stays_and_is_not_tried_again() -> None:
    for first in (CHOSEN, replace(SIMILAR, pinned=True)):
        state = ON_AIR.put(QueueState(items=(first, AFTER)))
        assert resolve_failed(state.put(FINDING), REFUSED) == Outcome(state.put(DUE))


def test_no_song_leaves_while_another_one_starts() -> None:
    state = ON_AIR.put(QueueState(items=(SIMILAR, AFTER))).put(LOADING)
    assert resolve_failed(state.put(FINDING), REFUSED) == Outcome(state.put(DUE))
