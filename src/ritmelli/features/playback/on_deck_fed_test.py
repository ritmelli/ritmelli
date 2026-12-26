from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckFed, LoadDeck
from ritmelli.features.playback.on_deck_fed import deck_fed
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.kernel import Outcome, State

FED = DeckFed(LoadDeck("memory:mock:one", 0.0, False, None))
STARVED = PlaybackState(Track("mock:one", "One"), "loading", anchor=Anchor(9, 12.5))


def test_a_starved_deck_plays_again_and_keeps_its_anchor() -> None:
    assert deck_fed(State().put(STARVED), FED) == Outcome(
        State().put(replace(STARVED, status="playing"))
    )


@pytest.mark.parametrize(
    "deck", [replace(STARVED, starting=True), replace(STARVED, status="paused")]
)
def test_a_track_on_its_way_and_a_paused_deck_stay_as_they_are(
    deck: PlaybackState,
) -> None:
    start = State().put(deck)
    assert deck_fed(start, FED) == Outcome(start)
