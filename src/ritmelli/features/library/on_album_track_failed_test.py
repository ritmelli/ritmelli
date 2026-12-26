from dataclasses import replace

from ritmelli.features.library.on_album_track_failed import album_track_failed
from ritmelli.features.library.on_album_track_found_again_test import AGAIN, MINE
from ritmelli.features.library.on_album_track_found_test import STEP
from ritmelli.features.library.state import LibraryState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import AlbumTrackFailed, FindAlbumTrack, Hit
from ritmelli.storage.effects import SaveShelf


def test_a_failed_lookup_tries_again_after_60_s() -> None:
    asked = FindAlbumTrack(Hit("youtube:aaaaaaaaaaa", "One", 200.0, None, None), None)
    assert album_track_failed(State(), AlbumTrackFailed(asked, "no answer")) == Outcome(
        State(), effects=(Wait(60.0, lane="library.covers"),)
    )


def test_a_failed_lookup_by_the_title_of_the_source_goes_on_to_the_next_record() -> (
    None
):
    start = State().put(LibraryState(shelf=(MINE,)))
    looked = (replace(MINE, cover_looked_up=True),)
    assert album_track_failed(start, AlbumTrackFailed(AGAIN, "no answer")) == Outcome(
        start.put(LibraryState(shelf=looked)),
        effects=(SaveShelf(looked), STEP),
    )
