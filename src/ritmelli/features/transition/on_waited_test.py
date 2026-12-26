from dataclasses import replace

import pytest

from ritmelli.audio.effects import DropTransition
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed_off_air_test import LOADING
from ritmelli.features.transition.on_deck_changed_test import ARMED, ONE, PLAN
from ritmelli.features.transition.on_next_changed import next_changed
from ritmelli.features.transition.on_next_changed_test import LOOKUP, NOW_FIRST, WAIT
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.features.transition.upcoming_test import EARLY, PLAYING, SHELF, WAITING
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.ports.clock.effects import Waited
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import FindAudio

WAITED = Waited(WAIT, "2026-01-01T00:00:01+00:00")
CHANGED = TransitionState(stage="finding", qid="q2", burst="changed")
ON_AIR = PLAYING[PlaybackState]
PAUSED = PlaybackState(replace(ONE, duration=100.0), "paused")
STARVED = replace(ON_AIR, status="loading")
REPEATED = replace(ON_AIR, repeat=True)
NEXT = Resolve(EARLY.ref, lane="transition.next", similar=True, on_air=ONE.ref)
FILE = FindAudio("r5", lane="transition.next")


@pytest.mark.parametrize(
    ("state", "after", "asked"),
    [
        (NOW_FIRST.put(CHANGED), TransitionState(stage="finding", qid="q3"), LOOKUP),
        (PLAYING.put(replace(WAITING, burst="changed")), WAITING, EARLY),
    ],
)
def test_the_end_of_a_burst_asks_once_for_the_first_entry_of_now(
    state: State, after: TransitionState, asked: Effect
) -> None:
    for deck in (ON_AIR, PAUSED, STARVED):
        state = state.put(deck)
        ended = waited(state, WAITED)
        assert ended == Outcome(state.put(after), effects=(asked,))
        assert waited(ended.state, WAITED) == Outcome(ended.state)


def test_a_queue_emptied_in_a_burst_asks_nothing_at_its_end() -> None:
    state = State().put(QueueState())
    emptied = state.put(TransitionState(stage="due", burst="changed"))
    assert waited(emptied, WAITED) == Outcome(state.put(TransitionState(stage="due")))


def test_the_end_of_a_wait_with_nothing_left_to_ask_asks_nothing() -> None:
    waiting = replace(WAITING, burst="changed")
    asked = [
        queue.put(deck).put(TransitionState(stage=stage, qid="q3", burst="asked"))
        for queue in (NOW_FIRST, PLAYING, SHELF, State())
        for deck in (PlaybackState(), ON_AIR, PAUSED, STARVED, LOADING, REPEATED)
        for stage in ("waiting", "finding", "planning", "armed", "idle")
    ]
    for state in (
        *asked,
        NOW_FIRST.put(CHANGED),
        NOW_FIRST.put(LOADING).put(CHANGED),
        PLAYING.put(REPEATED).put(waiting),
        PLAYING.put(QueueState()).put(waiting),
        SHELF.put(waiting),
        State().put(ON_AIR).put(TransitionState(stage="due", burst="changed")),
    ):
        ended = replace(state[TransitionState], burst=None)
        assert waited(state, WAITED) == Outcome(state.put(ended))


def test_the_first_change_and_the_end_of_the_wait_ask_for_the_first_entry() -> None:
    for stage in ("due", "finding", "planning", "armed"):
        left = replace(ARMED, stage=stage, done=PLAN)
        drop = (DropTransition(),) if stage in ("planning", "armed") else ()
        for state, qid, lookup in ((SHELF, "q20", FILE), (PLAYING, "q4", NEXT)):
            finding = replace(left, stage="finding", qid=qid, coming=None)
            more = state.put(replace(finding, burst="changed"))
            for event in (NextChanged(), NextChanged(swapped=True)):
                assert next_changed(state.put(left), event) == Outcome(
                    state.put(replace(finding, burst="asked")), (*drop, lookup, WAIT)
                )
                for burst in ("asked", "changed"):
                    each = state.put(replace(left, burst=burst))
                    assert next_changed(each, event) == Outcome(more, (*drop, WAIT))
            assert waited(more, WAITED) == Outcome(state.put(finding), (lookup,))
