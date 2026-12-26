from dataclasses import replace

import pytest

from ritmelli.audio.effects import StopDeck
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.resumed import resumed
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_failed_test import RUNNING
from ritmelli.features.queue.on_download_lost import download_lost
from ritmelli.features.queue.state import DeckAsked, DownloadLost, Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State, message
from ritmelli.sources.effects import Resolve

TWO = "youtube:bbbbbbbbbbb"
LOST = DownloadLost(TWO, "gone")
DROPPED = Track(TWO, "Two")
WAITING = message("ritmelli.features.queue", "queue.stream_refused", detail="403")
LOADING = PlaybackState(DROPPED, "loading", WAITING, starting=True)
WAITED = State().put(LibraryState(downloads=(replace(RUNNING, status="error"),)))
RETRYING = QueueState(retrying=TWO, retries=1)
MOVED = (DeckChanged(moved=True),)
OTHERS = (
    PlaybackState(Track("youtube:ccccccccccc", "Three"), "loading", starting=True),
    PlaybackState(DROPPED, "playing"),
)


@pytest.mark.parametrize(
    ("queue", "left"),
    (
        (QueueState(), QueueState()),
        (RETRYING, QueueState(history=(DROPPED,), played=(TWO,))),
    ),
)
def test_the_deck_waiting_for_the_file_stops_and_a_retried_track_goes_to_history(
    queue: QueueState, left: QueueState
) -> None:
    why = {"title": "Two", "detail": "gone"}
    error = message("ritmelli.features.queue", "queue.play_failed", **why)
    assert download_lost(WAITED.put(queue).put(LOADING), LOST) == Outcome(
        WAITED.put(left).put(PlaybackState(error=error)),
        effects=(StopDeck(lane="deck.load"),),
        events=MOVED,
    )


@pytest.mark.parametrize("deck", OTHERS)
def test_a_deck_off_the_loading_of_the_video_stays(deck: PlaybackState) -> None:
    assert download_lost(WAITED.put(deck), LOST) == Outcome(WAITED.put(deck))


def test_the_queue_goes_on_when_the_download_of_a_retried_track_fails() -> None:
    start = WAITED.put(replace(RETRYING, items=(Entry("q1", "mock:one", "One"),)))
    one = PlaybackState(
        Track("mock:one", "One"), "loading", anchor=Anchor(0, 0.0), starting=True
    )
    left = QueueState(history=(DROPPED,), played=(TWO,))
    stop, resolve = StopDeck(lane="deck.load"), Resolve("mock:one", lane="deck.load")
    assert download_lost(start.put(LOADING), LOST) == Outcome(
        WAITED.put(left).put(one), effects=(stop, resolve), events=MOVED
    )


def test_resume_then_plays_the_retried_track_not_the_one_before() -> None:
    before = Track("mock:one", "One")
    start = WAITED.put(replace(RETRYING, history=(before,))).put(LOADING)
    stopped = download_lost(start, LOST).state
    assert resumed(stopped).events == (DeckAsked(DROPPED, 0.0, False),)
