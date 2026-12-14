from dataclasses import replace

import pytest

from ritmelli.audio.effects import StopDeck
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_download_lost import download_lost
from ritmelli.features.queue.state import DownloadLost
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State, message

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
