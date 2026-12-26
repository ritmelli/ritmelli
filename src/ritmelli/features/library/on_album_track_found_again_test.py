from dataclasses import replace

import pytest

from ritmelli.features.library.on_album_track_found import album_track_found
from ritmelli.features.library.on_album_track_found_test import (
    ASKED,
    COVER,
    ONE,
    STEP,
    TWO,
    VIDEO,
)
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import AlbumTrack, AlbumTrackFound, FindAlbumTrack
from ritmelli.storage.effects import SaveShelf

SAVED = replace(TWO, title="Band - Two", channel=None, source_title="Band - Two")
MINE = replace(SAVED, title="Mine")
FIRST = replace(ASKED, hit=replace(ASKED.hit, title=SAVED.title, channel=None))
AGAIN = replace(FIRST, lane="library.source_title")
ALBUM = AlbumTrack("youtube:bbbbbbbbbbb", "Two", "Singer", COVER, 212.0)


def _by(name: str) -> FindAlbumTrack:
    return replace(FIRST, hit=replace(FIRST.hit, title=name))


def _looked(record: Record, asked: FindAlbumTrack, album: AlbumTrack | None) -> Record:
    start = State().put(LibraryState(shelf=(ONE, record)))
    done = album_track_found(start, AlbumTrackFound(asked, album))
    shelf = done.state[LibraryState].shelf
    assert done.effects == (SaveShelf(shelf), STEP)
    return shelf[1]


@pytest.mark.parametrize("name", ["Mine", "Two"])
def test_a_name_with_no_album_is_looked_up_once_more_by_the_title_of_the_source(
    name: str,
) -> None:
    record = replace(SAVED, title=name)
    start = State().put(LibraryState(shelf=(ONE, record)))
    missed = album_track_found(start, AlbumTrackFound(_by(name), None))
    assert missed == Outcome(start, effects=(AGAIN,))
    assert _looked(record, AGAIN, None) == replace(record, cover_looked_up=True)


@pytest.mark.parametrize(
    ("name", "asked"),
    [("Mine", AGAIN), (SAVED.title, AGAIN), ("TWO", _by("Two"))],
)
def test_the_album_of_either_title_gives_the_cover_and_keeps_the_name(
    name: str, asked: FindAlbumTrack
) -> None:
    record = replace(SAVED, title=name)
    assert _looked(record, asked, ALBUM) == replace(
        record,
        thumb=COVER,
        video_thumb=VIDEO,
        album_title=name,
        album_artist="Singer",
        cover_looked_up=True,
    )


def test_a_record_never_renamed_or_with_no_source_title_is_looked_up_once() -> None:
    old = replace(MINE, source_title=None)
    assert _looked(SAVED, FIRST, None) == replace(SAVED, cover_looked_up=True)
    assert _looked(MINE, FIRST, None) == replace(MINE, cover_looked_up=True)
    assert _looked(old, _by("Mine"), None) == replace(old, cover_looked_up=True)
