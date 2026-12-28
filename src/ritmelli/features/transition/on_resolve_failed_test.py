from collections.abc import Callable
from dataclasses import replace
from typing import Literal

import pytest

from ritmelli.audio.effects import LoadDeck, PrepareTransition, TransitionFailed
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_audio_missing import audio_missing
from ritmelli.features.transition.on_next_changed_test import TWO
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolve_failed_again_test import ON_AIR
from ritmelli.features.transition.on_resolved_test import FINDING, PLANNING
from ritmelli.features.transition.on_transition_failed import transition_failed
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Event, Outcome, Result, State
from ritmelli.sources.effects import Resolve, ResolveFailed
from ritmelli.storage.effects import AudioMissing, FindAudio

REFUSED = ResolveFailed(Resolve("mock:refuse", lane="transition.next"), "refused")
ORIGINAL = replace(TWO, ref=REFUSED.of.ref)
QUEUED = ON_AIR.put(QueueState(items=(ORIGINAL,)))
MISSING = AudioMissing(FindAudio("r2", lane="transition.next"))
BROKEN = PrepareTransition(LoadDeck("memory:broken", 0.0, False, None))


@pytest.mark.parametrize(
    ("react", "event", "ref", "stage"),
    [
        (resolve_failed, REFUSED, "mock:refuse", "finding"),
        (audio_missing, MISSING, "shelf:r2", "finding"),
        (transition_failed, TransitionFailed(BROKEN, "broken"), TWO.ref, "planning"),
    ],
)
def test_a_failed_lookup_or_plan_lets_the_track_end_with_no_transition(
    react: Callable[[State, Event], Outcome[Result]],
    event: Event,
    ref: str,
    stage: Literal["finding", "planning"],
) -> None:
    queued = ON_AIR.put(QueueState(items=(replace(TWO, ref=ref),)))
    state = queued.put(TransitionState(stage=stage, qid="q2"))
    assert react(state, event) == Outcome(state.put(TransitionState(stage="due")))


def test_a_failure_that_comes_after_the_transition_left_its_stage_does_nothing() -> (
    None
):
    state = State().put(TransitionState(stage="waiting"))
    assert resolve_failed(state, REFUSED) == Outcome(state)
    assert audio_missing(state, MISSING) == Outcome(state)


def test_a_failed_try_with_another_left_asks_it_and_the_transition_keeps_finding() -> (
    None
):
    state = QUEUED.put(TransitionState(stage="finding", qid="q2"))
    again = replace(REFUSED.of, attempt=2, until=15.0)
    tried = replace(REFUSED, again=again)
    assert resolve_failed(state, tried) == Outcome(state, reply_on=again)
    planning = QUEUED.put(PLANNING)
    assert resolve_failed(planning, tried) == Outcome(planning)


def test_a_failure_before_the_queue_change_leaves_the_lookup_active() -> None:
    for items in ((), (TWO,), (replace(ORIGINAL, qid="q3"),)):
        queue = State().put(QueueState(items=items))
        state = queue.put(TransitionState(stage="finding", qid="q2"))
        assert resolve_failed(state, REFUSED) == Outcome(state)
    other = replace(ORIGINAL, qid="q3")
    moved = QUEUED.put(QueueState((other, ORIGINAL)))
    active = moved.put(FINDING)
    due = moved.put(TransitionState(stage="due"))
    assert resolve_failed(active, REFUSED) == Outcome(due)
