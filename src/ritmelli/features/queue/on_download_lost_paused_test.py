from dataclasses import replace

from ritmelli.audio.effects import StopDeck
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_download_lost import download_lost
from ritmelli.features.queue.state import DownloadLost
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State, message

TWO = Track("youtube:bbbbbbbbbbb", "Two")
LOST = DownloadLost(TWO.ref, "gone")
REFUSED = message("ritmelli.features.queue", "queue.stream_refused", detail="403")
WAITING = PlaybackState(TWO, "paused", REFUSED, starting=True)


def test_a_deck_paused_while_it_waits_for_the_file_stops_when_it_is_lost() -> None:
    why = {"title": "Two", "detail": "gone"}
    error = message("ritmelli.features.queue", "queue.play_failed", **why)
    assert download_lost(State().put(WAITING), LOST) == Outcome(
        State().put(PlaybackState(error=error)),
        effects=(StopDeck(lane="deck.load"),),
        events=(DeckChanged(moved=True),),
    )


def test_a_paused_deck_that_plays_the_stream_stays_when_the_file_is_lost() -> None:
    on_stream = State().put(replace(WAITING, error=None, starting=False))
    assert download_lost(on_stream, LOST) == Outcome(on_stream)
