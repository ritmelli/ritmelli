from dataclasses import replace

import pytest

from ritmelli.features.library.on_album_track_found import album_track_found
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import AlbumTrack, AlbumTrackFound, FindAlbumTrack, Hit
from ritmelli.storage.effects import SaveShelf

VIDEO = "https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg"
COVER = "https://lh3.googleusercontent.com/album=w544-h544"
ONE = Record("r1", "One", 200.0, "aaaaaaaaaaa", None, None, "2000-01-01T00:00:00")
TWO = Record(
    "r2", "Two (Video)", 215.0, "dQw4w9WgXcQ", VIDEO, "Band", "2000-01-01T00:00:00"
)
MINE = replace(TWO, title="Mine")
COVERED = replace(TWO, thumb=COVER, video_thumb=VIDEO)
ASKED = FindAlbumTrack(
    Hit("youtube:dQw4w9WgXcQ", TWO.title, 215.0, "Band", VIDEO), None, tag="cover"
)
BY_AUTOPLAY = FindAlbumTrack(replace(ASKED.hit, title="Two"), "video")
START = State().put(LibraryState(shelf=(ONE, TWO)))
STEP = Wait(2.0, lane="library.covers")


def _album(cover: str | None) -> AlbumTrackFound:
    return AlbumTrackFound(
        ASKED, AlbumTrack("youtube:bbbbbbbbbbb", "Two", "Singer", cover, 212.0)
    )


@pytest.mark.parametrize(
    ("record", "cover", "looked"),
    [
        (TWO, COVER, replace(COVERED, album_title="Two")),
        (TWO, None, replace(TWO, album_title="Two")),
        (MINE, COVER, replace(COVERED, title="Mine", album_title="Mine")),
    ],
)
def test_an_album_track_names_a_record_unless_renamed_and_gives_its_artist_and_cover(
    record: Record, cover: str | None, looked: Record
) -> None:
    start = State().put(LibraryState(shelf=(ONE, record)))
    shelf = (ONE, replace(looked, album_artist="Singer", cover_looked_up=True))
    assert album_track_found(start, _album(cover)) == Outcome(
        start.put(LibraryState(shelf=shelf)), effects=(SaveShelf(shelf), STEP)
    )


def test_no_album_track_only_marks_the_record_as_looked_up() -> None:
    shelf = (ONE, replace(TWO, cover_looked_up=True))
    assert album_track_found(START, AlbumTrackFound(ASKED, None)) == Outcome(
        START.put(LibraryState(shelf=shelf)), effects=(SaveShelf(shelf), STEP)
    )


def test_a_record_off_the_shelf_stays_out_and_an_autoplay_lookup_changes_none() -> None:
    start = State().put(LibraryState(shelf=(ONE,)))
    assert album_track_found(start, _album(COVER)) == Outcome(start, effects=(STEP,))
    named = replace(COVERED, album_title="Two", album_artist="Singer")
    shown = State().put(LibraryState(shelf=(ONE, named)))
    found = replace(_album(COVER), of=BY_AUTOPLAY)
    assert album_track_found(shown, found) == Outcome(shown, effects=(STEP,))
