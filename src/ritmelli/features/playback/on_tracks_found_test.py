from dataclasses import replace

from ritmelli.features.library.state import DownloadAsked, LibraryState, Record
from ritmelli.features.playback.on_tracks_found import tracks_found
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.state import DeckAsked
from ritmelli.kernel import Outcome, Rejected, State
from ritmelli.sources.effects import Hit, SearchTracks, TracksFound

ASKED = SearchTracks("two", 1, 0)
VIDEO = "bbbbbbbbbbb"
TWO = Hit(f"youtube:{VIDEO}", "Two", 180.0, "Mock", "thumb")
HORN = Record("r1", "Horn", 5.0, "aaaaaaaaaaa", None, None, "2000-01-01")
START = State().put(LibraryState(shelf=(HORN,)))


def test_no_hit_or_a_first_hit_longer_than_a_day_refuses() -> None:
    long = Hit("mock:long", "Long", 86400.5, None, None)
    assert tracks_found(START, TracksFound(ASKED, ())) == Outcome(
        START, rejected=Rejected("playback.not_found")
    )
    assert tracks_found(START, TracksFound(ASKED, (long, TWO))) == Outcome(
        START, rejected=Rejected("playback.too_long")
    )


def test_the_first_hit_plays_and_downloads() -> None:
    shelved = Hit("youtube:aaaaaaaaaaa", "Horn (video)", 5.0, None, None)
    two = Track("mock:two", "Two", 180.0, "Mock", "thumb")
    sure = replace(two, ref=TWO.ref, video=VIDEO, from_youtube=True)
    for track in (two, sure):
        hits = (replace(TWO, ref=track.ref), shelved)
        asked = (DeckAsked(track, 0.0, False), DownloadAsked(track.ref, "Two"))
        assert tracks_found(START, TracksFound(ASKED, hits)) == Outcome(
            START, events=asked
        )
