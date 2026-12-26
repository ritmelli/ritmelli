from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckMarked, MarkDeck
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.on_next_changed_test import FINDING, NOW_FIRST
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import FindAudio

MARKED = DeckMarked(MarkDeck(20.0, lane="transition.mark"), 960)
WAITING = TransitionState(stage="waiting")


def test_a_mark_with_an_empty_queue_waits_for_a_first_entry() -> None:
    state = State().put(QueueState()).put(WAITING)
    assert deck_marked(state, MARKED) == Outcome(
        state.put(TransitionState(stage="due"))
    )


@pytest.mark.parametrize(
    ("ref", "lookup"),
    [
        ("shelf:r2", FindAudio("r2", lane="transition.next")),
        ("youtube:abcdefghijk", Resolve("youtube:abcdefghijk", lane="transition.next")),
    ],
)
def test_a_mark_looks_up_the_stream_of_the_first_entry_of_the_queue(
    ref: str, lookup: Effect
) -> None:
    items = (Entry("q2", ref, "Two"), Entry("q3", "mock:three", "Three"))
    state = State().put(QueueState(items=items)).put(WAITING)
    finding = TransitionState(stage="finding", qid="q2")
    assert deck_marked(state, MARKED) == Outcome(state.put(finding), effects=(lookup,))


def test_a_mark_that_comes_after_the_transition_left_waiting_does_nothing() -> None:
    state = State().put(TransitionState())
    assert deck_marked(state, MARKED) == Outcome(state)


def test_a_mark_during_a_burst_asks_for_the_first_entry_of_now() -> None:
    queue = QueueState(items=(Entry("q2", "mock:two", "Two"),))
    state = State().put(queue).put(replace(WAITING, burst="changed"))
    assert deck_marked(state, MARKED) == Outcome(
        state.put(TransitionState(stage="finding", qid="q2", burst="asked")),
        effects=(Resolve("mock:two", lane="transition.next"),),
    )
    lookup = Resolve("mock:three", lane="transition.next")
    for burst in ("asked", "changed"):
        state = NOW_FIRST.put(replace(WAITING, burst=burst))
        assert deck_marked(state, MARKED) == Outcome(state.put(FINDING), (lookup,))
