from dataclasses import replace

import pytest

from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import (
    ALBUM,
    ASKED,
    CHOSEN,
    CLIP,
    OTHER,
    VIDEO,
)
from ritmelli.features.autoplay.state import SimilarAsked
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Event, State
from ritmelli.sources.effects import AlbumTrack, AlbumTrackFound

FOUND = AlbumTrackFound(ASKED, AlbumTrack(ALBUM, "Song", "Artist, Guest", None, 238.0))
RECORD = Record("r1", "Mine", None, ALBUM[8:], None, None, "")
SHELF = State().put(LibraryState(shelf=(RECORD,)))


def answered(start: State, *items: Entry) -> tuple[list[str], tuple[Event, ...]]:
    done = swap_for_album_track(start.put(QueueState(items)), FOUND)
    return [each.qid for each in done.state[QueueState].items], done.events


@pytest.mark.parametrize(
    "mine",
    [
        replace(CHOSEN, title="Artist - Song (feat. Guest)"),
        replace(CHOSEN, title="Song", channel="Guest - Topic"),
        replace(CHOSEN, ref="shelf:r1"),
        replace(CHOSEN, ref="youtube:https://youtu.be/album000001", video=ALBUM[8:]),
        replace(CHOSEN, ref=CLIP),
    ],
)
def test_a_similar_video_of_a_song_a_person_chose_leaves_and_asks_for_another(
    mine: Entry,
) -> None:
    deck = SHELF.put(PlaybackState(track_of(SHELF, mine), "playing"))
    playing = answered(deck, VIDEO, OTHER)
    assert playing == (["q2"], (NextChanged(), SimilarAsked()))
    assert answered(SHELF, mine, OTHER, VIDEO) == (["q1", "q2"], (SimilarAsked(),))
    assert answered(SHELF, mine, replace(VIDEO, pinned=True)) == (["q1", "q3"], ())
