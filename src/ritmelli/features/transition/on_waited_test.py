from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.went_ahead import went_ahead
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.on_deck_changed_test import ONE, PLAN
from ritmelli.features.transition.on_resolve_failed import resolve_failed
from ritmelli.features.transition.on_resolve_failed_again_test import (
    AFTER,
    CHOSEN,
    LOOKUP,
    OFFLINE,
    ON_AIR,
    SIMILAR,
    UNMOVED,
)
from ritmelli.features.transition.on_waited import waited
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result
from ritmelli.ports.clock.effects import Wait, Waited

TWO = replace(ONE, ref="mock:two")
QUEUED = ON_AIR.put(QueueState(items=(CHOSEN, AFTER)))
FINDING = QUEUED.put(TransitionState(stage="finding", qid="q20"))
FAILED = resolve_failed(FINDING, OFFLINE)
PLAYING = FAILED.state
AGAIN = next(each for each in FAILED.effects if isinstance(each, Wait))
ENDED = Waited(AGAIN, "2026-01-01T00:00:20+00:00")


def test_the_entry_that_failed_is_looked_up_again() -> None:
    finding = TransitionState(done=PLAN, stage="finding", qid="q20")
    due = PLAYING.put(replace(finding, stage="due", qid=None))
    asked = Outcome[Result](PLAYING.put(finding), effects=(LOOKUP,))
    assert waited(due, ENDED) == asked


def test_a_paused_or_a_starved_deck_waits_again_and_asks_nothing() -> None:
    for deck in (PlaybackState(ONE, "paused"), PlaybackState(ONE, "loading")):
        held = PLAYING.put(deck)
        assert waited(held, ENDED) == Outcome(held, effects=(AGAIN,))


def test_another_song_on_air_or_first_entry_or_a_stopped_deck_asks_nothing() -> None:
    for state in (
        PLAYING.put(PlaybackState(TWO, "playing")),
        PLAYING.put(QueueState(items=(replace(CHOSEN, qid=AFTER.qid),))),
        PLAYING.put(QueueState(items=(replace(CHOSEN, ref=AFTER.ref),))),
        PLAYING.put(QueueState()),
        PLAYING.put(PlaybackState()),
        PLAYING.put(PlaybackState(ONE, "ended")),
    ):
        assert waited(state, ENDED) == Outcome(state)
    played = went_ahead(FINDING, qid=AFTER.qid)
    assert played is not None
    due = played.state.put(TransitionState(stage="due"))
    assert resolve_failed(played.state, OFFLINE) == Outcome(due)


def test_a_refused_similar_song_is_looked_up_again_unless_a_person_moved_it() -> None:
    finding = ON_AIR.put(QueueState(items=(SIMILAR,))).put(FINDING[TransitionState])
    due = finding.put(TransitionState(stage="due"))
    moved = QueueState(items=(replace(SIMILAR, pinned=True),))
    asked = (replace(LOOKUP, similar=True, on_air=ONE.ref),)
    refused = replace(ENDED, of=UNMOVED)
    assert waited(due, refused) == Outcome(finding, effects=asked)
    assert waited(due.put(moved), refused) == Outcome(due.put(moved))
    assert waited(due.put(moved), ENDED) == Outcome(finding.put(moved), effects=asked)


def test_a_wait_that_ends_in_another_stage_asks_nothing() -> None:
    for stage in ("idle", "waiting", "finding", "planning", "armed", "overlap"):
        state = PLAYING.put(TransitionState(stage=stage, qid="q20"))
        assert waited(state, ENDED) == Outcome(state)
