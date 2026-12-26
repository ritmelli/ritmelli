from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckFailed, LoadDeck, StopDeck
from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Message, Outcome, Rejected, State

TWO = "youtube:bbbbbbbbbbb"
RUNNING = Download(TWO, "download", "Two", "running", 0.5, None, None, True, 0.0)
FORBIDDEN = DeckFailed(LoadDeck(f"memory:{TWO}", 0.0, False, None), "403")
LOADING = PlaybackState(Track(TWO, "Two"), "loading", starting=True)
MOVED = (DeckChanged(moved=True),)
STOPPED = (StopDeck(lane="deck.load"),)


def test_an_entry_whose_deck_failed_stays_out_and_the_deck_says_why() -> None:
    deck = State().put(PlaybackState(Track("mock:broken", "Broken")))
    event = DeckFailed(
        LoadDeck("memory:mock:broken", 0.0, False, None), "mock stream broken"
    )
    why = {"title": "Broken", "detail": "mock stream broken"}
    text = 'Couldn\'t play "Broken" (mock stream broken).'
    assert deck_failed(deck, event) == Outcome(
        State().put(PlaybackState(error=Message("queue.play_failed", why, text))),
        effects=STOPPED,
        events=MOVED,
        rejected=Rejected("queue.play_failed", **why),
    )


def test_a_failure_that_finds_no_track_on_the_deck_drops() -> None:
    empty = State().put(PlaybackState())
    event = DeckFailed(
        LoadDeck("memory:mock:broken", 0.0, False, None), "mock stream broken"
    )
    assert deck_failed(empty, event) == Outcome(empty)


@pytest.mark.parametrize("deck", (LOADING, replace(LOADING, status="paused")))
def test_a_deck_loading_a_video_that_still_downloads_waits_for_its_file_paused_or_not(
    deck: PlaybackState,
) -> None:
    start = State().put(LibraryState(downloads=(RUNNING,))).put(deck)
    assert deck_failed(start, FORBIDDEN) == Outcome(
        start, result=NowPlaying(TWO, "Two")
    )


@pytest.mark.parametrize(
    ("download", "deck"),
    (
        (replace(RUNNING, status="done"), LOADING),
        (replace(RUNNING, id="youtube:ccccccccccc"), LOADING),
    ),
)
def test_a_deck_with_no_download_of_its_video_running_says_why(
    download: Download, deck: PlaybackState
) -> None:
    library = State().put(LibraryState(downloads=(download,)))
    why = {"title": "Two", "detail": "403"}
    error = Message("queue.play_failed", why, 'Couldn\'t play "Two" (403).')
    assert deck_failed(library.put(deck), FORBIDDEN) == Outcome(
        library.put(PlaybackState(error=error)),
        effects=STOPPED,
        events=MOVED,
        rejected=Rejected("queue.play_failed", **why),
    )
