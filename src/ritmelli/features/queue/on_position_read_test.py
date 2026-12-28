from dataclasses import replace

import pytest

from ritmelli.audio.effects import DropTransition, PositionRead, ReadPosition, SeekDeck
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_position_read import position_read
from ritmelli.features.queue.ops.went_back import WentBack
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.ops.cancel_preparation_test import ARMED
from ritmelli.features.transition.state import DeckChanged, TransitionState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import SaveShelf

ZERO = Track("mock:zero", "Zero")
ONE = Track("mock:one", "One")
TWO = Track("shelf:r2", "Two", 200.0, "Channel", "mock:cover")
READ = ReadPosition("shelf:r2")
HISTORY = QueueState(history=(ZERO, ONE))
R2 = Record("r2", "Two", 200.0, None, None, None, "2000-01-01T00:00:00", 30.0)
SHELF = State().put(LibraryState(shelf=(R2,)))


def test_past_3_s_or_with_no_history_the_record_starts_over_and_ended_plays() -> None:
    playing = SHELF.put(HISTORY).put(PlaybackState(TWO, "playing"))
    assert position_read(playing, PositionRead(READ, 3.5)) == Outcome(
        playing, effects=(SeekDeck(0.0),), result=WentBack("start")
    )
    ended = State().put(PlaybackState(TWO, "ended"))
    assert position_read(ended, PositionRead(READ, 1.0)) == Outcome(
        State().put(PlaybackState(TWO, "playing")),
        effects=(SeekDeck(0.0),),
        result=WentBack("start"),
    )


def test_up_to_3_s_the_record_queued_again_keeps_its_second_unless_it_ended() -> None:
    three = Entry("q1", "mock:three", "Three")
    start = SHELF.put(replace(HISTORY, items=(three,), next_qid=2))
    playing = PlaybackState(TWO, "playing", anchor=Anchor(9, 3.0))
    two = Entry("q2", "shelf:r2", "Two", 200.0, "Channel", "mock:cover")
    left = SHELF.put(QueueState(items=(two, three), history=(ZERO,), next_qid=3))
    deck = PlaybackState(ONE, "loading", anchor=Anchor(0, 0.0), starting=True)
    resolve, back = Resolve("mock:one", lane="deck.load"), WentBack("previous")
    shelf = (replace(R2, last_position=3.0),)
    went = position_read(start.put(playing), PositionRead(READ, 3.0))
    after = left.put(LibraryState(shelf=shelf)).put(deck)
    moved = (DeckChanged(moved=True),)
    assert went == Outcome(
        after, effects=(SaveShelf(shelf), resolve), events=moved, result=back
    )
    held = position_read(start.put(playing).put(ARMED), PositionRead(READ, 3.0))
    assert held.state == after.put(TransitionState())
    assert held.effects == (SaveShelf(shelf), DropTransition(), resolve)
    ended = start.put(replace(playing, status="ended"))
    went = position_read(ended, PositionRead(READ, 3.0))
    assert went == Outcome(
        left.put(deck), effects=(resolve,), events=moved, result=back
    )


@pytest.mark.parametrize(
    "deck",
    [
        PlaybackState(),
        PlaybackState(ONE, "playing"),
        PlaybackState(TWO, "loading", anchor=Anchor(0, 0.0), starting=True),
    ],
)
def test_a_deck_that_changed_before_the_second_came_refuses_and_stays(
    deck: PlaybackState,
) -> None:
    start = State().put(HISTORY).put(deck)
    assert position_read(start, PositionRead(READ, 1.0)) == Outcome(
        start, rejected=Rejected("queue.deck_changed")
    )


def test_a_read_to_save_keeps_the_second_and_leaves_the_deck_and_the_history() -> None:
    start = SHELF.put(HISTORY).put(PlaybackState(ONE, "loading", starting=True))
    saved = (replace(R2, last_position=12.5),)
    read = PositionRead(ReadPosition("save:shelf:r2"), 12.46)
    after = start.put(LibraryState(shelf=saved))
    assert position_read(start, read) == Outcome(after, effects=(SaveShelf(saved),))
