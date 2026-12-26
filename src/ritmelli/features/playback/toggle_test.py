from ritmelli.audio.effects import PauseDeck, ResumeDeck, StopDeck
from ritmelli.features.playback.ops.paused_test import QUIET
from ritmelli.features.playback.ops.started import started
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.playback.toggle import Toggle
from ritmelli.features.queue.state import StreamAsked
from ritmelli.kernel import Outcome, State
from ritmelli.testing import run

ONE = Track("mock:one", "One")


def test_two_toggles_pause_the_playing_deck_and_then_play_it_on() -> None:
    pause = run(PlaybackState(status="playing"), Toggle())
    assert pause == Outcome(
        State().put(PlaybackState(status="paused")),
        effects=(PauseDeck(), QUIET),
    )
    assert run(pause.state, Toggle()) == Outcome(
        State().put(PlaybackState(status="playing")), effects=(ResumeDeck(),)
    )


def test_a_record_toggled_twice_while_it_loads_starts_playing_at_its_second() -> None:
    start = Anchor(0, 30.0)
    loading = State().put(PlaybackState(ONE, "loading", anchor=start, starting=True))
    pause = run(loading, Toggle())
    held = PlaybackState(ONE, "paused", anchor=start, starting=True)
    stop_old = (StopDeck(), QUIET)
    assert pause == Outcome(State().put(held), effects=stop_old)
    resume = run(pause.state, Toggle())
    assert resume == Outcome(loading, events=(StreamAsked(),))
    done = started(resume.state, 7, 30.0)
    playing = PlaybackState(ONE, "playing", anchor=Anchor(7, 30.0))
    assert (done.state[PlaybackState], done.effects) == (playing, ())
