from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckFed
from ritmelli.features.playback.on_deck_fed import deck_fed
from ritmelli.features.playback.on_deck_starved_test import PLAYING, STARVED
from ritmelli.features.playback.state import PlaybackState
from ritmelli.kernel import Outcome, State

FED = DeckFed(STARVED.of)
LOADING = replace(PLAYING, status="loading")


def test_a_starved_deck_plays_again_and_keeps_its_anchor() -> None:
    assert deck_fed(State().put(LOADING), FED) == Outcome(
        State().put(replace(LOADING, status="playing"))
    )


@pytest.mark.parametrize(
    "deck", [replace(LOADING, starting=True), replace(LOADING, status="paused")]
)
def test_a_track_on_its_way_and_a_paused_deck_stay_as_they_are(
    deck: PlaybackState,
) -> None:
    start = State().put(deck)
    assert deck_fed(start, FED) == Outcome(start)
