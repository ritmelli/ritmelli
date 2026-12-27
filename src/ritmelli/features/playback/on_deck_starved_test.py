from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckStarved, LoadDeck
from ritmelli.features.playback.on_deck_starved import deck_starved
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.kernel import Outcome, State

STARVED = DeckStarved(LoadDeck("memory:mock:one", 0.0, False, None))
PLAYING = PlaybackState(Track("mock:one", "One"), "playing", anchor=Anchor(9, 12.5))


def test_a_playing_deck_says_loading_and_keeps_its_anchor() -> None:
    assert deck_starved(State().put(PLAYING), STARVED) == Outcome(
        State().put(replace(PLAYING, status="loading"))
    )


@pytest.mark.parametrize("deck", [PlaybackState(), replace(PLAYING, status="paused")])
def test_a_deck_that_does_not_play_stays_as_it_is(deck: PlaybackState) -> None:
    start = State().put(deck)
    assert deck_starved(start, STARVED) == Outcome(start)
