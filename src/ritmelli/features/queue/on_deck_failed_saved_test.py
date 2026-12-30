from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckFailed, LoadDeck
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.ops.retry import retry
from ritmelli.features.queue.ops.retry_test import DROPPED, RESOLVE, VIDEO
from ritmelli.features.queue.ops.stream_failed_test import LOADING
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import FindAudio

RECORD = Record("R1", "Dropped", 300.0, "aaaaaaaaaaa", None, None, "2026-01-01")
LIBRARY = LibraryState(shelf=(RECORD,), listen_ref="shelf:R1")
BROKEN = DeckFailed(LoadDeck("memory:shelf:R1", 200.0, False, None), "no audio")
REFUSED = DeckFailed(LoadDeck(f"memory:{VIDEO}", 200.0, False, None), "403")


@pytest.mark.parametrize("deck", (LOADING, replace(LOADING, status="paused")))
def test_a_saved_file_that_does_not_play_goes_on_from_its_stream_only_once(
    deck: PlaybackState,
) -> None:
    deck = replace(deck, repeat=True)
    saved = replace(deck, track=Track("shelf:R1", "Dropped", 300.0), load_sent=True)
    streamed = State().put(replace(LIBRARY, listen_ref=VIDEO)).put(deck)
    failed = deck_failed(State().put(LIBRARY).put(saved), BROKEN)
    assert failed == Outcome(streamed, reply_on=RESOLVE)
    refused = deck_failed(streamed, REFUSED).rejected
    assert refused is not None and refused.key == "queue.play_failed"


def test_a_stream_that_keeps_dropping_asks_twice_for_a_file_that_does_not_play() -> (
    None
):
    state = State().put(LIBRARY).put(PlaybackState(DROPPED, "playing"))
    for _ in range(2):
        again = retry(state, 200.0)
        assert again and again.effects == (FindAudio("R1", lane="deck.load"),)
        failed = deck_failed(again.state, BROKEN)
        assert failed.reply_on == RESOLVE
        state = failed.state
    assert retry(state, 200.0) is None
