from dataclasses import replace

from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_stream_asked import stream_asked
from ritmelli.features.queue.state import QueueState, StreamAsked, Waiting
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve

SONG = Track("youtube:dropped0001", "Dropped", 300.0, similar=True)
DECK = PlaybackState(SONG, "loading", anchor=Anchor(0, 200.0), starting=True)
WAITS = QueueState(waiting=Waiting(SONG, 200.0, 1))


def test_only_a_song_that_waits_is_asked_for_and_once_until_its_answer() -> None:
    start = State().put(DECK).put(WAITS)
    asked = start.put(replace(WAITS, retrying=SONG.ref))
    assert stream_asked(start, StreamAsked()) == Outcome(
        asked, effects=(Resolve(SONG.ref, lane="deck.load", similar=True),)
    )
    first_try = start.put(QueueState(waiting=Waiting(SONG, 0.0)))
    paused = start.put(replace(DECK, status="paused"))
    for state in (asked, first_try, paused, start.put(QueueState())):
        assert stream_asked(state, StreamAsked()) == Outcome(state)
