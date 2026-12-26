from typing import Literal

import pytest

from ritmelli.audio.effects import DeckResumed, ResumeDeck
from ritmelli.features.library.state import DeckHeard
from ritmelli.features.playback.on_deck_resumed import deck_resumed
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.kernel import Outcome, State

ONE = Track("mock:one", "One")
RESUMED = DeckResumed(ResumeDeck(), 9, 12.5)


@pytest.mark.parametrize("status", ["playing", "loading"])
def test_the_deck_plays_from_the_anchor_of_the_resume_also_if_it_starved_before(
    status: Literal["playing", "loading"],
) -> None:
    playing = State().put(PlaybackState(ONE, status))
    after = State().put(PlaybackState(ONE, "playing", anchor=Anchor(9, 12.5)))
    heard = DeckHeard("mock:one", 12.5, True)
    assert deck_resumed(playing, RESUMED) == Outcome(after, events=(heard,))


def test_a_resume_that_comes_after_the_deck_paused_again_changes_nothing() -> None:
    paused = State().put(PlaybackState(ONE, "paused"))
    assert deck_resumed(paused, RESUMED) == Outcome(paused)
