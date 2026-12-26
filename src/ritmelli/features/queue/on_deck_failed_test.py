from dataclasses import replace
from unittest.mock import Mock

import pytest

from ritmelli.audio.effects import DeckFailed, LoadDeck, StopDeck
from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.sources.effects import Resolve

TWO = "youtube:bbbbbbbbbbb"
RUNNING = Download(TWO, "download", "Two", "running", 0.5, None, None, True, 0.0)
FORBIDDEN = DeckFailed(LoadDeck("https://two.invalid", 0.0, False, None), "403")
LOADING = PlaybackState(Track(TWO, "Two", 213.0), "loading", starting=True)
MOVED = (DeckChanged(moved=True),)
STOPPED = (StopDeck(lane="deck.load"),)


def test_an_entry_whose_deck_failed_stays_out_and_the_deck_says_why() -> None:
    deck = State().put(PlaybackState(Track("mock:broken", "Broken", similar=True)))
    event = DeckFailed(
        LoadDeck("https://broken.invalid", 0.0, False, None), "mock stream broken"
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
def test_a_deck_with_no_download_of_its_video_running_waits_for_a_temporary_one(
    download: Download, deck: PlaybackState
) -> None:
    library = State().put(LibraryState(downloads=(download,)))
    sent = library.put(replace(deck, load_sent=True))
    backup = Resolve(TWO, stream_error="403", lane="deck.load")
    assert deck_failed(sent, FORBIDDEN) == Outcome(library.put(deck), reply_on=backup)
    growing = Mock(spec=LoadDeck, streaming=True, over_http=False)
    assert deck_failed(sent, DeckFailed(growing, "broken")).rejected is not None
