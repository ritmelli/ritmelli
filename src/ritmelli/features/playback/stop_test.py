from ritmelli.audio.effects import ReadPosition, SilenceQuickSounds, StopDeck
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.play import Play
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.features.playback.stop import Stop
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State
from ritmelli.testing import run

MOVED = (DeckChanged(moved=True),)
STOPPED = State().put(PlaybackState()).put(AutoplayState())


def test_the_record_read_goes_to_the_history_and_the_quick_sound_stops() -> None:
    one, horn = Track("mock:one", "One"), QuickSound("shelf:r1", "Horn", 0)
    deck = PlaybackState(one, "playing", on_top=(horn,))
    read, stop = ReadPosition("save:mock:one"), StopDeck(lane="deck.load")
    assert run(deck, Stop()) == Outcome(
        STOPPED.put(QueueState(history=(one,))),
        effects=(read, stop, SilenceQuickSounds(lane="quick.find")),
        events=MOVED,
    )


def test_a_record_that_ended_goes_to_the_history_with_no_read() -> None:
    one = Track("mock:one", "One")
    assert run(PlaybackState(one, "ended"), Stop()) == Outcome(
        STOPPED.put(QueueState(history=(one,))),
        effects=(StopDeck(lane="deck.load"), SilenceQuickSounds(lane="quick.find")),
        events=MOVED,
    )


def test_the_stop_takes_the_lane_of_a_quick_sound_asked_before_it() -> None:
    horn = Record("r2", "Horn", 5.0, None, None, None, "")
    asked = run(LibraryState(shelf=(horn,)), Play("r2"))
    (find,) = asked.effects
    lanes = {effect.lane for effect in run(asked.state, Stop()).effects}
    assert find.lane in lanes - {None}
