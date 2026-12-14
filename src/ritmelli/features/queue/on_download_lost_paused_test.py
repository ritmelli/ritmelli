from dataclasses import replace

from ritmelli.audio.effects import StopDeck
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_download_lost import download_lost
from ritmelli.features.queue.state import DownloadLost
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State, message

TWO = Track("youtube:bbbbbbbbbbb", "Two")
LOST = DownloadLost(TWO.ref, "gone")
WAITING = PlaybackState(TWO, "paused", starting=True)


def test_a_deck_paused_while_it_waits_for_the_file_stops_when_it_is_lost() -> None:
    why = {"title": "Two", "detail": "gone"}
    error = message("ritmelli.features.queue", "queue.play_failed", **why)
    assert download_lost(State().put(WAITING), LOST) == Outcome(
        State().put(PlaybackState(error=error)),
        effects=(StopDeck(lane="deck.load"),),
        events=(DeckChanged(moved=True),),
    )


def test_a_paused_deck_whose_stream_opens_stays_when_the_file_is_lost() -> None:
    opening = State().put(replace(WAITING, load_sent=True))
    assert download_lost(opening, LOST) == Outcome(opening)
