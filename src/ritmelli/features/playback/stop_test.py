from ritmelli.audio.effects import ReadPosition
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.ops.stopped_test import STOP
from ritmelli.features.playback.play import Play
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.features.playback.stop import Stop
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.ops import cancel_preparation_test as mix
from ritmelli.features.transition.state import DeckChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.testing import run

MOVED = (DeckChanged(moved=True),)
STOPPED = State().put(PlaybackState()).put(AutoplayState())


def test_the_record_read_goes_to_the_history_and_the_quick_sound_stops() -> None:
    one, horn = Track("mock:one", "One"), QuickSound("shelf:r1", "Horn", 0)
    deck = PlaybackState(one, "playing", on_top=(horn,))
    assert run(deck, Stop()) == Outcome(
        STOPPED.put(QueueState(history=(one,))),
        effects=(ReadPosition("save:mock:one"), *STOP),
        events=MOVED,
    )
    held = TransitionState(stage="due", armed=mix.ARMED.armed)
    stopped = run(State().put(deck).put(held), Stop())
    assert stopped.state[TransitionState] == TransitionState()


def test_a_record_that_ended_goes_to_the_history_with_no_read() -> None:
    one = Track("mock:one", "One")
    assert run(PlaybackState(one, "ended"), Stop()) == Outcome(
        STOPPED.put(QueueState(history=(one,))),
        effects=STOP,
        events=MOVED,
    )


def test_the_stop_takes_the_lanes_of_a_quick_sound_and_a_next_try_before_it() -> None:
    horn = Record("r2", "Horn", 5.0, None, None, None, "")
    asked = run(LibraryState(shelf=(horn,)), Play("r2"))
    (find,) = asked.effects
    similar = PlaybackState(Track("mock:one", "One", similar=True), "loading")
    waiting = stream_failed(asked.state.put(similar), "offline", None)
    *_, again = waiting.effects
    lanes = {effect.lane for effect in run(waiting.state, Stop()).effects}
    assert {find.lane, again.lane} <= lanes - {None}
    assert run(mix.PENDING.state, Stop()).effects[0] == mix.CANCEL
