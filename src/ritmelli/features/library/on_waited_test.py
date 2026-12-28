from dataclasses import replace

import pytest

from ritmelli.features.library.on_waited import waited
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.track_video_test import GOT, LINKED
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait, Waited
from ritmelli.sources.effects import FindAlbumTrack, Hit
from ritmelli.storage.effects import SaveShelf

ONE = Record("r1", "One", 200.0, None, None, None, "2000-01-01T00:00:00")
TWO = Record("r2", "Two", None, None, None, None, "2000-01-01T00:00:00")
LISTEN = LibraryState(
    shelf=(ONE, TWO), listen_from=10.0, listen_left=30.0, analyzed=("r1", "r2")
)
WAIT = Wait(30.0, lane="library.listen")
LAP = Wait(200.0, lane="library.listen")
THUMB = "https://i.ytimg.com/vi/eeeeeeeeeee/mqdefault.jpg"
DUE = Record("r5", "Five", 190.0, "eeeeeeeeeee", THUMB, "Band", "2000-01-01T00:00:00")
NOT_DUE = (
    replace(DUE, id="r3", youtube_id="ccccccccccc", cover_looked_up=True),
    replace(DUE, id="r4", youtube_id="ddddddddddd", duration=None),
    ONE,
)
COVERS = Wait(2.0, lane="library.covers")


AT = "2026-01-01T00:00:00+00:00"


def _ended(wait: Wait) -> Waited:
    return Waited(wait, AT)


def _start(deck: PlaybackState, ref: str) -> State:
    return State().put(deck).put(replace(LISTEN, listen_ref=ref))


def test_the_wait_on_a_record_with_no_duration_counts_one_listen() -> None:
    start = _start(
        PlaybackState(Track("shelf:r2", "Two"), "playing", repeat=True), "shelf:r2"
    )
    shelf = (ONE, replace(TWO, plays=1, played_at=AT))
    counted = replace(
        LISTEN, shelf=shelf, listen_ref="shelf:r2", listen_from=40.0, listen_left=0.0
    )
    assert waited(start, _ended(WAIT)) == Outcome(
        start.put(counted), effects=(SaveShelf(shelf),)
    )

    track = Track(GOT.id, LINKED.title)
    other = replace(GOT, id="youtube:https://example.com/other", record_id=TWO.id)
    linked = LibraryState((TWO, LINKED), (other, GOT), listen_ref=GOT.id)
    deck = State().put(linked).put(PlaybackState(track, "playing"))
    counted = waited(deck, _ended(WAIT)).state[LibraryState]
    assert counted.shelf == (TWO, replace(LINKED, plays=1, played_at=AT))
    live = deck.put(PlaybackState(replace(track, video="bbbbbbbbbbb"), "playing"))
    assert waited(live, _ended(WAIT)) == Outcome(live)


def test_each_lap_counts_again_with_the_repeat_on_also_on_a_starved_deck() -> None:
    start = _start(PlaybackState(Track("shelf:r1", "One"), "playing"), "shelf:r1")
    first = waited(start, _ended(WAIT))
    shelf = (replace(ONE, plays=1, played_at=AT), TWO)
    lap = replace(
        LISTEN, shelf=shelf, listen_ref="shelf:r1", listen_from=40.0, listen_left=200.0
    )
    assert first == Outcome(start.put(lap), effects=(SaveShelf(shelf), LAP))
    looping = first.state.put(
        PlaybackState(Track("shelf:r1", "One"), "loading", repeat=True)
    )
    later = "2026-01-01T00:03:20+00:00"
    shelf = (replace(ONE, plays=2, played_at=later), TWO)
    assert waited(looping, Waited(LAP, later)) == Outcome(
        looping.put(replace(lap, shelf=shelf)), effects=(SaveShelf(shelf), LAP)
    )


@pytest.mark.parametrize(
    "deck",
    [
        PlaybackState(Track("shelf:r1", "One"), "paused"),
        PlaybackState(Track("shelf:r2", "Two"), "playing"),
    ],
)
def test_a_paused_deck_or_another_record_counts_nothing(deck: PlaybackState) -> None:
    start = _start(deck, "shelf:r1")
    assert waited(start, _ended(WAIT)) == Outcome(start)


def test_the_covers_wait_asks_the_album_track_of_the_first_record_due() -> None:
    named = replace(DUE, source_title="Video of five")
    start = State().put(LibraryState(shelf=(*NOT_DUE, named)))
    hit = Hit("youtube:eeeeeeeeeee", "Five", 190.0, "Band", THUMB)
    assert waited(start, _ended(COVERS)) == Outcome(
        start, effects=(FindAlbumTrack(hit, None, tag="cover"),)
    )


def test_the_covers_wait_with_no_record_due_waits_one_more_step() -> None:
    start = State().put(LibraryState(shelf=NOT_DUE))
    assert waited(start, _ended(COVERS)) == Outcome(
        start, effects=(Wait(2.0, lane="library.covers"),)
    )
