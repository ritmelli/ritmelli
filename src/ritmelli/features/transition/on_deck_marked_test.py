from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckMarked, MarkDeck
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_found import audio_found
from ritmelli.features.transition.on_deck_handed_over_test import THREE
from ritmelli.features.transition.on_deck_marked import deck_marked
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import AudioFound, FindAudio

MARKED = DeckMarked(MarkDeck(20.0, lane="transition.mark"), 960)
WAITING = TransitionState(stage="waiting")
TWO = Record("r2", "Two", 180.0, "bbbbbbbbbbb", None, None, "2026-01-01")
SAVED = State().put(LibraryState(shelf=(TWO,))).put(WAITING)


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


@pytest.mark.parametrize("similar", [False, True])
def test_a_saved_song_is_prepared_from_its_file_as_its_record(similar: bool) -> None:
    two = Entry("q2", "youtube:bbbbbbbbbbb", "Two", 180.0, similar=similar)
    record, find = replace(two, ref="shelf:r2"), FindAudio("r2", lane="transition.next")
    marked = deck_marked(SAVED.put(QueueState(items=(two, THREE))), MARKED)
    found = SAVED.put(QueueState(items=(record, THREE)))
    finding = TransitionState(stage="finding", qid="q2")
    assert marked == Outcome(found.put(finding), effects=(find,))
    prepared = audio_found(marked.state, AudioFound(find, "memory:shelf:r2")).state
    assert prepared[TransitionState].stage == "planning"
