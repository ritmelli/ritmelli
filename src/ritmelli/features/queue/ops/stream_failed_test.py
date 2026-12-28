from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckFailed, LoadDeck
from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_failed_test import STOPPED
from ritmelli.features.queue.ops.advance_test import Q1
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve

VIDEO = "youtube:aaaaaaaaaaa"
DROPPED = Track(VIDEO, "Dropped", 300.0)
LOADING = PlaybackState(DROPPED, "loading", anchor=Anchor(0, 200.0), starting=True)
RUNNING = Download(VIDEO, "download", "Dropped", "running", 0.5, None, None, True, 0.0)


def waiting_for_file(state: State, load: LoadDeck) -> State:
    return deck_failed(state, DeckFailed(load, "broken")).state


def test_a_new_stream_that_plays_nothing_moves_the_queue_on() -> None:
    queue = QueueState(items=(Q1,), retrying=VIDEO)
    one = Track("mock:one", "One")
    deck = PlaybackState(one, "loading", anchor=Anchor(0, 0.0), starting=True)
    left = QueueState(history=(DROPPED,), played=(VIDEO,))
    assert stream_failed(State().put(queue).put(LOADING), "403", None) == Outcome(
        State().put(left).put(deck),
        effects=(Resolve("mock:one", lane="deck.load"),),
        events=(DeckChanged(moved=True),),
    )


def test_a_retried_track_that_waits_for_its_download_stays_out_of_history() -> None:
    queue = QueueState(retrying=VIDEO, retries=1)
    sent = replace(LOADING, load_sent=True)
    start = State().put(LibraryState(downloads=(RUNNING,))).put(queue).put(sent)
    assert stream_failed(start, "403", None) == Outcome(
        start.put(LOADING), result=NowPlaying(VIDEO, "Dropped")
    )


def test_an_unplayable_similar_track_advances_to_the_next_one() -> None:
    head = Entry("q3", "youtube:ccccccccccc", "Three", similar=True)
    broken = replace(DROPPED, similar=True)
    queue = QueueState(items=(head,), history=(Track("mock:one", "One"),))
    start = State().put(queue).put(replace(LOADING, track=broken))
    moved = stream_failed(start, "403", None)
    assert moved.state[QueueState].items == ()
    assert moved.state[QueueState].history == queue.history
    assert moved.state[QueueState].played == (VIDEO,)
    assert moved.state[PlaybackState].status == "loading"
    assert moved.effects == (Resolve(head.ref, lane="deck.load", similar=True),)
    assert moved.events == (DeckChanged(moved=True),)
    assert moved.reply_on is None
    assert moved.rejected is not None and moved.rejected.key == "queue.play_failed"


@pytest.mark.parametrize("retrying", (None, VIDEO))
def test_a_failed_recommendation_stays_quiet_on_pause(retrying: str | None) -> None:
    queue = QueueState(items=(Q1,), retrying=retrying)
    paused = replace(LOADING, track=replace(DROPPED, similar=True), status="paused")
    failed = stream_failed(State().put(queue).put(paused), "403", None)
    assert failed.state[QueueState].items == queue.items
    assert failed.state[QueueState].retrying is None
    assert failed.state[PlaybackState].status == "idle"
    assert failed.state[PlaybackState].anchor is None
    assert failed.rejected is not None and failed.rejected.key == "queue.play_failed"
    assert failed.effects == STOPPED and failed.reply_on is None


def test_the_last_retried_recommendation_is_retired() -> None:
    deck = replace(LOADING, track=replace(DROPPED, similar=True))
    state = State().put(deck).put(QueueState(retrying=VIDEO))
    assert stream_failed(state, "403", None).state[QueueState].retrying is None
