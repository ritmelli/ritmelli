from dataclasses import replace

import pytest

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed_test import ONE, PLAN
from ritmelli.features.transition.on_resolve_failed_again_test import (
    AFTER,
    AGAIN,
    CHOSEN,
    LOOKUP,
    MOVED,
    SIMILAR,
)
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.ports.clock.effects import Waited

ENDED = Waited(AGAIN, "2026-01-01T00:00:20+00:00")
QUEUE = QueueState(items=(CHOSEN, AFTER))
DUE = State().put(TransitionState(stage="due"))
PLAYING = DUE.put(PlaybackState(ONE, "playing")).put(QUEUE)


def test_the_entry_that_failed_is_looked_up_again() -> None:
    finding = TransitionState(done=PLAN, stage="finding", qid="q20")
    similar = replace(LOOKUP, similar=True, on_air=ONE.ref)
    for first in (CHOSEN, SIMILAR, MOVED):
        lookup = similar if first.similar else LOOKUP
        for items in ((first, AFTER), (first,)):
            state = PLAYING.put(QueueState(items=items))
            due = state.put(replace(finding, stage="due", qid=None))
            asked = Outcome[Result](state.put(finding), effects=(lookup,))
            assert waited(due, ENDED) == asked


def test_a_paused_or_a_starved_deck_waits_again_and_asks_nothing() -> None:
    for deck in (PlaybackState(ONE, "paused"), PlaybackState(ONE, "loading")):
        held = PLAYING.put(deck)
        assert waited(held, ENDED) == Outcome(held, effects=(AGAIN,))


@pytest.mark.parametrize(
    "state",
    [
        PLAYING.put(QueueState(items=(AFTER, CHOSEN))),
        PLAYING.put(QueueState()),
        PLAYING.put(PlaybackState()),
    ],
)
def test_another_first_entry_or_a_stopped_deck_asks_nothing(
    state: State,
) -> None:
    assert waited(state, ENDED) == Outcome(state)


def test_a_wait_that_ends_in_another_stage_asks_nothing() -> None:
    for stage in ("idle", "waiting", "finding", "planning", "armed", "overlap"):
        state = PLAYING.put(TransitionState(stage=stage, qid="q20"))
        assert waited(state, ENDED) == Outcome(state)
