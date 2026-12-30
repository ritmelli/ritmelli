from dataclasses import replace

import pytest

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState
from ritmelli.features.queue.state import ChannelWanted, Entry, QueueState
from ritmelli.features.transition.on_resolved import resolved
from ritmelli.features.transition.on_resolved_test import (
    FINDING,
    FOUND,
    PLANNING,
    QUEUE,
    TWO,
    prepared,
)
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.analysis.effects import StopAnalysis


@pytest.mark.parametrize(
    ("library", "autoplay"), [("r1", None), (None, "youtube:similar0001")]
)
def test_the_prepare_stops_the_child_of_the_analysis_in_flight(
    library: str | None, autoplay: str | None
) -> None:
    analyzing = LibraryState(shelf=(TWO,), analyzing=library)
    state = State().put(analyzing).put(AutoplayState(analyzing=autoplay))
    state = state.put(QUEUE).put(FINDING)
    assert resolved(state, FOUND) == Outcome(
        state.put(PLANNING),
        effects=(StopAnalysis(), prepared("memory:two", -9.0)),
        events=(ChannelWanted(),),
    )


@pytest.mark.parametrize(
    "first",
    [
        (),
        (replace(QUEUE.items[0], qid="q3"),),
        (Entry("q3", "mock:three", "Three"),),
    ],
)
def test_a_stream_found_while_its_entry_is_not_first_leaves_the_lookup_due(
    first: tuple[Entry, ...],
) -> None:
    due = State().put(QueueState(items=first)).put(TransitionState(stage="due"))
    assert resolved(due.put(FINDING), FOUND) == Outcome(due)
