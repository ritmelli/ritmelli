from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import FindChannel

ADDED = "2000-01-01T00:00:00"
OLD = Record("r1", "One", 200.0, "aaaaaaaaaaa", None, "Tide", ADDED)
STEP = Wait(15.0, lane="library.channels")


def test_the_channels_wait_asks_the_channel_of_an_old_record_on_the_deck() -> None:
    playing = State().put(PlaybackState(Track("shelf:r1", "One"), "playing"))
    start = playing.put(LibraryState((OLD,)))
    ref = "youtube:aaaaaaaaaaa"
    asked = playing.put(LibraryState((OLD,), channels_asked=(ref,)))
    assert waited(start, Waited(STEP, ADDED)) == Outcome(
        asked, effects=(FindChannel(ref), STEP)
    )
