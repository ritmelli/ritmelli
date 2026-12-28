from dataclasses import replace

import pytest

from ritmelli.audio.effects import DeckFailed, LoadDeck, StopDeck
from ritmelli.features.library.ops.download import download
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.ops.stopped import stopped
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.on_deck_asked import deck_asked
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_download_lost import download_lost
from ritmelli.features.queue.on_download_lost_test import WAITED
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.on_resolved import resolved
from ritmelli.features.queue.ops.advance_test import Q1
from ritmelli.features.queue.state import DeckAsked, DownloadLost, QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State, message
from ritmelli.sources.effects import Resolve, Resolved, ResolveFailed

TWO = Track("youtube:bbbbbbbbbbb", "Two")
LOST = DownloadLost(TWO.ref, "gone")
WAITING = PlaybackState(TWO, "paused", starting=True)
OPENING = replace(WAITING, load_sent=True)
LOADING = deck_asked(State(), DeckAsked(TWO, 0.0, False)).state
ASKING, _ = download(LOADING, TWO.ref, TWO.title)
ASK = Resolve(TWO.ref, lane="deck.load")
OPENED = Resolved(ASK, "https://stream.invalid/audio")
REFUSED = ResolveFailed(ASK, "403")


def _with_the_download_failed(state: State) -> State:
    [job] = state[LibraryState].downloads
    return state.put(LibraryState(downloads=(replace(job, status="error"),)))


def test_a_deck_paused_while_it_waits_for_the_file_stops_when_it_is_lost() -> None:
    why = {"title": "Two", "detail": "gone"}
    error = message("ritmelli.features.queue", "queue.play_failed", **why)
    assert download_lost(WAITED.put(WAITING), LOST) == Outcome(
        WAITED.put(PlaybackState(error=error)),
        effects=(StopDeck(lane="deck.load"),),
        events=(DeckChanged(moved=True),),
    )


@pytest.mark.parametrize("deck", (OPENING, replace(OPENING, status="loading")))
def test_a_deck_whose_stream_opens_stays_when_the_file_is_lost(
    deck: PlaybackState,
) -> None:
    opening = _with_the_download_failed(ASKING).put(deck)
    assert download_lost(opening, LOST) == Outcome(opening)


def test_losing_a_similar_tracks_file_stops_the_old_deck_and_loads_the_next() -> None:
    waiting = replace(WAITING, track=replace(TWO, similar=True), status="loading")
    start = WAITED.put(waiting).put(QueueState(items=(Q1,)))
    moved = download_lost(start, LOST)
    assert moved.effects == (
        StopDeck(lane="deck.load"),
        Resolve(Q1.ref, lane="deck.load"),
    )


def test_a_download_lost_while_the_stream_is_asked_leaves_it_to_the_stream() -> None:
    failed = _with_the_download_failed(ASKING)
    assert download_lost(failed, LOST) == Outcome(failed)


def test_a_deck_left_by_its_stream_refused_or_dead_stops_with_the_download() -> None:
    opened = resolved(ASKING, OPENED)
    assert isinstance(opened.reply_on, LoadDeck)
    died = deck_failed(opened.state, DeckFailed(opened.reply_on, "403"))
    live = Track("youtube:https://youtube.com/live/bbbbbbbbbbb", "Two")
    waits = [resolve_failed(ASKING, REFUSED), died]
    idle, _ = stopped(waits[0].state)
    fresh = deck_asked(idle, DeckAsked(live, 0.0, False))
    failed = _with_the_download_failed(fresh.state)
    assert failed[PlaybackState].status == "loading"
    assert download_lost(failed, LOST) == Outcome(failed)
    for source, track in ((live, TWO), (TWO, live)):
        start, _ = download(State(), source.ref, source.title)
        deck = deck_asked(start, DeckAsked(track, 0.0, False)).state
        waits.append(resolve_failed(deck, ResolveFailed(Resolve(track.ref), "403")))
    for waiting in waits:
        (shared,) = waiting.state[LibraryState].downloads
        assert shared.play and not waiting.rejected
        failed = _with_the_download_failed(waiting.state)
        lost = download_lost(failed, DownloadLost(shared.id, "gone"))
        assert lost.effects == (StopDeck(lane="deck.load"),)
        assert lost.state[PlaybackState].track is None
