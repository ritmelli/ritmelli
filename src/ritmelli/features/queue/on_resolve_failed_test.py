from dataclasses import replace

import pytest

from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_failed_test import STOPPED
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Message, Outcome, Rejected, State
from ritmelli.sources.effects import Resolve, ResolveFailed

DROPPED = Track("youtube:aaaaaaaaaaa", "Dropped", 300.0)
LOADING = PlaybackState(DROPPED, "loading", anchor=Anchor(0, 200.0), starting=True)
FAILED = ResolveFailed(Resolve(DROPPED.ref, lane="deck.load"), "HTTP Error 403")
RETRYING = QueueState(retrying=DROPPED.ref, retries=1)
Q1 = Entry("q1", "mock:one", "One")
MOVED = (DeckChanged(moved=True),)


def test_an_entry_whose_stream_was_refused_stays_out_and_the_deck_says_why() -> None:
    deck = State().put(PlaybackState(Track("mock:refuse", "Refuse")))
    event = ResolveFailed(Resolve("mock:refuse"), "mock refused")
    why = {"title": "Refuse", "detail": "mock refused"}
    text = 'Couldn\'t play "Refuse" (mock refused).'
    assert resolve_failed(deck, event) == Outcome(
        State().put(PlaybackState(error=Message("queue.play_failed", why, text))),
        effects=STOPPED,
        events=MOVED,
        rejected=Rejected("queue.play_failed", **why),
    )


def test_a_failure_that_finds_no_track_on_the_deck_drops() -> None:
    empty = State().put(PlaybackState())
    event = ResolveFailed(Resolve("mock:refuse"), "mock refused")
    assert resolve_failed(empty, event) == Outcome(empty)


def test_a_refused_address_of_a_video_that_still_downloads_waits_for_its_file() -> None:
    two = "youtube:bbbbbbbbbbb"
    running = Download(two, "download", "Two", "running", 0.5, None, None, True, 0.0)
    deck = PlaybackState(Track(two, "Two"), "loading")
    start = State().put(LibraryState(downloads=(running,))).put(deck)
    refused = ResolveFailed(Resolve(two), "Sign in to confirm")
    text = (
        "YouTube didn't allow the audio to play right away (Sign in to confirm)."
        " It will play as soon as the download finishes."
    )
    error = Message("queue.stream_refused", {"detail": "Sign in to confirm"}, text)
    assert resolve_failed(start, refused) == Outcome(
        start.put(replace(deck, error=error)), result=NowPlaying(two, "Two")
    )


def test_a_backup_given_up_for_a_finished_save_leaves_the_song_to_its_file() -> None:
    given_up = replace(FAILED, of=replace(FAILED.of, stream_error="403"))
    saved = State().put(LOADING)
    result = NowPlaying(DROPPED.ref, "Dropped")
    assert resolve_failed(saved, given_up) == Outcome(saved, result=result)
    swapped = replace(LOADING, track=replace(DROPPED, ref="shelf:aaaaaaaaaaa"))
    for deck in (swapped, replace(LOADING, backup=(given_up.of,))):
        assert resolve_failed(saved.put(deck), given_up).rejected is not None


def test_a_new_stream_that_fails_moves_the_queue_on_and_the_error_stays() -> None:
    refused = Message("queue.play_failed", {"title": "Two"}, "Could not play Two.")
    queue = replace(RETRYING, items=(Q1,))
    start = State().put(queue).put(replace(LOADING, error=refused))
    one = Track("mock:one", "One")
    deck = PlaybackState(one, "loading", refused, anchor=Anchor(0, 0.0), starting=True)
    left = QueueState(history=(DROPPED,), played=(DROPPED.ref,))
    assert resolve_failed(start, FAILED) == Outcome(
        State().put(left).put(deck),
        effects=(Resolve("mock:one", lane="deck.load"),),
        events=MOVED,
    )


@pytest.mark.parametrize(
    ("queue", "left"),
    (
        (RETRYING, QueueState(history=(DROPPED,), played=(DROPPED.ref,))),
        (QueueState(items=(Q1,)), QueueState(items=(Q1,))),
    ),
)
def test_a_failed_stream_empties_the_deck_and_a_retried_track_goes_to_history(
    queue: QueueState, left: QueueState
) -> None:
    why = {"title": "Dropped", "detail": "HTTP Error 403"}
    text = 'Couldn\'t play "Dropped" (HTTP Error 403).'
    said = Message("queue.play_failed", why, text)
    assert resolve_failed(State().put(queue).put(LOADING), FAILED) == Outcome(
        State().put(left).put(PlaybackState(error=said)),
        effects=STOPPED,
        events=MOVED,
        rejected=Rejected("queue.play_failed", **why),
    )
