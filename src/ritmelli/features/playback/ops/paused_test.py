from dataclasses import replace

from ritmelli.audio.effects import LoadDeck, SilenceQuickSounds
from ritmelli.features.playback.ops.paused import paused
from ritmelli.features.playback.ops.play_stream import play_stream
from ritmelli.features.playback.state import Anchor, PlaybackState, QuickSound, Track
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve, Resolved

ONE = Track("mock:one", "One")
ON_TOP = (QuickSound("shelf:r2", "Two", 0),)


def test_a_loading_deck_pauses_with_no_pause_and_loads_from_its_start() -> None:
    start = Anchor(0, 42.0)
    loading = PlaybackState(ONE, "loading", anchor=start, on_top=ON_TOP, starting=True)
    state, effects = paused(State().put(loading))
    held = PlaybackState(ONE, "paused", anchor=start, starting=True)
    assert (state[PlaybackState], effects) == (held, (SilenceQuickSounds(),))
    resolved = Resolved(Resolve("mock:one", lane="deck.load"), "memory:mock:one")
    load_deck = LoadDeck("memory:mock:one", 42.0, False, None, lane="deck.load")
    assert play_stream(state, resolved) == Outcome(
        state.put(replace(held, load_sent=True)), reply_on=load_deck
    )


def test_with_nothing_playing_only_the_quick_sounds_stop() -> None:
    idle = State().put(PlaybackState(on_top=ON_TOP))
    assert paused(idle) == (State().put(PlaybackState()), (SilenceQuickSounds(),))
