from ritmelli.audio.effects import PauseDeck
from ritmelli.features.playback.ops.paused_test import QUIET
from ritmelli.features.playback.pause import Pause
from ritmelli.features.playback.state import PlaybackState, QuickSound, Track
from ritmelli.kernel import Outcome, State
from ritmelli.testing import run


def test_pause_stops_the_playing_deck_and_the_quick_sounds_with_no_result() -> None:
    one, two = Track("mock:one", "One"), QuickSound("shelf:r2", "Two", 0)
    playing = PlaybackState(one, "playing", on_top=(two,), next_play=1)
    assert run(playing, Pause()) == Outcome(
        State().put(PlaybackState(one, "paused", next_play=1)),
        effects=(PauseDeck(), QUIET),
    )
