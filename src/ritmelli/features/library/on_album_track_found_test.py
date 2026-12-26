from dataclasses import replace

import pytest

from ritmelli.features.library.on_album_track_found import album_track_found
from ritmelli.features.library.state import Download, LibraryState, Record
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
NAMED = replace(COVERED, title="Mine", album_title="Mine")
ASKED = FindAlbumTrack(
    Hit("youtube:dQw4w9WgXcQ", TWO.title, 215.0, "Band", VIDEO), None, tag="cover"
)
BY_NAME = replace(ASKED, hit=replace(ASKED.hit, title="Mine"))
DONE = Download("d2", "download", TWO.title, "done", 1.0, None, "r2", False, 0.0)
STEP = Wait(2.0, lane="library.covers")


def _album(asked: FindAlbumTrack, cover: str | None) -> AlbumTrackFound:
    return AlbumTrackFound(
        asked, AlbumTrack("youtube:bbbbbbbbbbb", "Two", "Singer", cover, 212.0)
    )


@pytest.mark.parametrize(
    ("record", "asked", "downloads", "cover", "looked"),
    [
        (TWO, ASKED, (DONE,), COVER, replace(COVERED, album_title="Two")),
        (MINE, ASKED, (DONE,), None, replace(MINE, album_title="Mine")),
        (MINE, ASKED, (), COVER, NAMED),
        (MINE, BY_NAME, (DONE,), COVER, NAMED),
    ],
)
def test_an_album_track_names_a_record_unless_renamed_and_gives_its_artist_and_cover(
    record: Record,
    asked: FindAlbumTrack,
    downloads: tuple[Download, ...],
    cover: str | None,
    looked: Record,
) -> None:
    library = LibraryState(shelf=(ONE, record), downloads=downloads)
    start = State().put(library)
    shelf = (ONE, replace(looked, album_artist="Singer", cover_looked_up=True))
    assert album_track_found(start, _album(asked, cover)) == Outcome(
        start.put(replace(library, shelf=shelf)), effects=(SaveShelf(shelf), STEP)
    )


def test_no_album_track_asks_again_only_by_a_name_given_since_the_download() -> None:
    library = LibraryState(shelf=(ONE, MINE), downloads=(DONE,))
    start = State().put(library)
    assert album_track_found(start, AlbumTrackFound(ASKED, None)) == Outcome(
        start, effects=(BY_NAME,)
    )
    too = replace(MINE, title="Mine too")
    for record, asked in ((TWO, ASKED), (MINE, BY_NAME), (too, BY_NAME)):
        start = State().put(replace(library, shelf=(ONE, record)))
        shelf = (ONE, replace(record, cover_looked_up=True))
        assert album_track_found(start, AlbumTrackFound(asked, None)) == Outcome(
            start.put(replace(library, shelf=shelf)), effects=(SaveShelf(shelf), STEP)
        )
    shelf = (ONE, replace(MINE, cover_looked_up=True))
    reopened = State().put(LibraryState(shelf=(ONE, MINE)))
    assert album_track_found(reopened, AlbumTrackFound(ASKED, None)) == Outcome(
        reopened.put(LibraryState(shelf=shelf)), effects=(SaveShelf(shelf), STEP)
    )


def test_a_record_that_left_the_shelf_during_the_lookup_stays_out() -> None:
    start = State().put(LibraryState(shelf=(ONE,)))
    assert album_track_found(start, _album(ASKED, COVER)) == Outcome(
        start, effects=(STEP,)
    )
