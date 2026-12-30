from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed_test import ONE
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.on_deck_marked_test import MARKED, WAITING
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolve_failed_again_test import (
    AFTER,
    CHOSEN,
    LOOKUP,
    REFUSED,
)
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.on_waited_test import ENDED, QUEUED
from ritmelli.features.transition.ops.quiet import quiet
from ritmelli.features.transition.state import TransitionState
from ritmelli.features.transition.upcoming_test import EARLY, FIRST, SIMILAR
from ritmelli.kernel import Outcome
from ritmelli.ports.clock.effects import Waited

QUIET = Waited(quiet(), "2026-01-01T00:00:01+00:00")
DUE = TransitionState(stage="due", burst="changed")
FINDING = TransitionState(stage="finding", qid=CHOSEN.qid)


def test_a_second_with_no_change_looks_up_the_song_that_is_first_then() -> None:
    passed_over = replace(DUE, stage="finding", qid=AFTER.qid)
    for before in (DUE, passed_over):
        for status in ("playing", "paused", "loading"):
            state = QUEUED.put(PlaybackState(ONE, status)).put(before)
            assert waited(state, QUIET) == Outcome(
                state.put(FINDING), effects=(LOOKUP,)
            )


def test_the_wait_ends_with_no_lookup_when_none_is_missing() -> None:
    front = QUEUED.put(QueueState(items=(AFTER, CHOSEN)))
    armed = TransitionState(stage="armed", qid=AFTER.qid, burst="changed")
    planning = replace(armed, stage="planning")
    for queued, before in (
        (QUEUED, replace(DUE, burst="asked")),
        (front, replace(FINDING, qid=AFTER.qid, burst="changed")),
        (front, armed),
        (QUEUED, armed),
        (front, planning),
        (QUEUED, planning),
        (front, TransitionState(burst="changed")),
    ):
        state = queued.put(before)
        left = replace(before, burst=None)
        assert waited(state, QUIET) == Outcome(state.put(left))
    for burst in ("asked", "changed"):
        marked = deck_marked(QUEUED.put(replace(WAITING, burst=burst)), MARKED)
        finding = QUEUED.put(replace(FINDING, burst="asked"))
        assert marked == Outcome(finding, effects=(LOOKUP,))
        refused = resolve_failed(marked.state, REFUSED).state
        due = QUEUED.put(TransitionState(stage="due"))
        assert waited(refused, QUIET) == Outcome(due)


def test_a_connection_retry_looks_up_unless_a_change_already_waits_to() -> None:
    changed = QUEUED.put(DUE)
    assert waited(changed, ENDED) == Outcome(changed)
    asked = QUEUED.put(replace(DUE, burst="asked"))
    finding = asked.put(replace(FINDING, burst="asked"))
    assert waited(asked, ENDED) == Outcome(finding, effects=(LOOKUP,))


def test_a_second_with_no_change_before_the_mark_asks_for_the_first_song_then() -> None:
    changed = replace(WAITING, burst="changed")
    for status in ("playing", "paused"):
        for items, early in (
            ((SIMILAR, CHOSEN), (EARLY,)),
            ((CHOSEN, SIMILAR), ()),
            ((), ()),
        ):
            state = FIRST.put(PlaybackState(ONE, status)).put(QueueState(items=items))
            ended = waited(state.put(changed), QUIET)
            assert ended == Outcome(state.put(WAITING), effects=early)
            asked = state.put(replace(WAITING, burst="asked"))
            assert waited(asked, QUIET) == Outcome(state.put(WAITING))
