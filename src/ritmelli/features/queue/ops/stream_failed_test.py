from dataclasses import replace

from ritmelli.features.library.state import Download, LibraryState
from ritmelli.features.playback.ops.started import NowPlaying
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.stream_failed import stream_failed
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import Resolve

VIDEO = "youtube:aaaaaaaaaaa"
DROPPED = Track(VIDEO, "Dropped", 300.0)
LOADING = PlaybackState(DROPPED, "loading", anchor=Anchor(0, 200.0), starting=True)
RUNNING = Download(VIDEO, "download", "Dropped", "running", 0.5, None, None, True, 0.0)


def test_a_new_stream_that_plays_nothing_moves_the_queue_on() -> None:
    queue = QueueState(items=(Entry("q1", "mock:one", "One"),), retrying=VIDEO)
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


def test_a_deck_that_already_plays_says_why_though_its_download_runs() -> None:
    playing = replace(LOADING, status="playing", starting=False)
    start = State().put(LibraryState(downloads=(RUNNING,))).put(playing)
    refused = Rejected("queue.play_failed", title="Dropped", detail="403")
    assert stream_failed(start, "403", None).rejected == refused
