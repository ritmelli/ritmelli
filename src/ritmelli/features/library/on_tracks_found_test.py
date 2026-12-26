from ritmelli.features.library.on_tracks_found import Found, tracks_found
from ritmelli.features.library.state import Download, DownloadAsked, LibraryState
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import DownloadAudio, Hit, SearchTracks, TracksFound
from ritmelli.storage.effects import SaveShelf

UP = State().put(LibraryState())
DOWN = State().put(LibraryState(youtube_down=True))


def test_the_hits_that_came_are_the_reply_and_youtube_is_up_again() -> None:
    one = Hit("mock:one", "One", 180.0, "Mock", None)
    found = TracksFound(SearchTracks("one", 8, 0), (one,))
    assert tracks_found(DOWN, found) == Outcome(UP, result=Found((one,)))


def test_the_search_of_a_save_downloads_the_first_hit_and_no_hit_refuses() -> None:
    one = Hit("mock:one", "One", 180.0, "Mock", None)
    found = TracksFound(SearchTracks("one", 1, 0, tag="save"), (one,))
    asked = Download(
        "mock:one", "download", "One", "running", 0.0, None, None, False, 0.0
    )
    assert tracks_found(State(), found) == Outcome(
        State().put(LibraryState(downloads=(asked,))),
        effects=(
            SaveShelf((), asked=(DownloadAsked("mock:one", "One"),)),
            DownloadAudio("mock:one", "mock:one"),
        ),
    )
    none = TracksFound(SearchTracks("zzz", 1, 0, tag="save"), ())
    refused = Rejected("save.not_found")
    assert tracks_found(DOWN, none) == Outcome(UP, rejected=refused)
