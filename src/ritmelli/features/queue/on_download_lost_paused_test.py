from dataclasses import replace

import pytest

from ritmelli.audio.effects import StopDeck
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_download_lost import download_lost
from ritmelli.features.queue.ops.advance_test import Q1
from ritmelli.features.queue.state import DownloadLost, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State, message
from ritmelli.sources.effects import Resolve

TWO = Track("youtube:bbbbbbbbbbb", "Two")
LOST = DownloadLost(TWO.ref, "gone")
WAITING = PlaybackState(TWO, "paused", starting=True)
OPENING = replace(WAITING, load_sent=True)


def test_a_deck_paused_while_it_waits_for_the_file_stops_when_it_is_lost() -> None:
    why = {"title": "Two", "detail": "gone"}
    error = message("ritmelli.features.queue", "queue.play_failed", **why)
    assert download_lost(State().put(WAITING), LOST) == Outcome(
        State().put(PlaybackState(error=error)),
        effects=(StopDeck(lane="deck.load"),),
        events=(DeckChanged(moved=True),),
    )


@pytest.mark.parametrize("deck", (OPENING, replace(OPENING, status="loading")))
def test_a_deck_whose_stream_opens_stays_when_the_file_is_lost(
    deck: PlaybackState,
) -> None:
    opening = State().put(deck)
    assert download_lost(opening, LOST) == Outcome(opening)


def test_losing_a_similar_tracks_file_stops_the_old_deck_and_loads_the_next() -> None:
    waiting = replace(WAITING, track=replace(TWO, similar=True), status="loading")
    start = State().put(waiting).put(QueueState(items=(Q1,)))
    moved = download_lost(start, LOST)
    assert moved.effects == (
        StopDeck(lane="deck.load"),
        Resolve(Q1.ref, lane="deck.load"),
    )
