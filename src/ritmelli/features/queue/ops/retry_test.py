import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.retry import retry
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import DeckChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import Resolve
from ritmelli.storage.effects import FindAudio

VIDEO = "youtube:aaaaaaaaaaa"
DROPPED = Track(VIDEO, "Dropped", 300.0)
RESOLVE = Resolve(VIDEO, lane="deck.load")


def test_a_second_drop_5_5_s_before_the_end_gets_the_second_new_stream() -> None:
    first = QueueState(retrying=VIDEO, retries=1)
    start = State().put(first).put(PlaybackState(DROPPED, "playing"))
    again = PlaybackState(DROPPED, "loading", anchor=Anchor(0, 294.5), starting=True)
    after = State().put(QueueState(retrying=VIDEO, retries=2)).put(again)
    moved = (DeckChanged(moved=True),)
    assert retry(start, 294.5) == Outcome(after, effects=(RESOLVE,), events=moved)


@pytest.mark.parametrize(
    ("track", "seconds"),
    (
        (DROPPED, 295.0),
        (Track("shelf:r1", "Shelf", 300.0), 200.0),
        (Track(VIDEO, "No length"), 200.0),
        (None, 200.0),
    ),
)
def test_no_new_stream_near_the_end_off_youtube_with_no_length_or_no_track(
    track: Track | None, seconds: float
) -> None:
    assert retry(State().put(PlaybackState(track, "playing")), seconds) is None


def test_a_cut_song_saved_by_a_link_looks_for_its_file_and_then_its_link() -> None:
    link = "https://example.com/two"
    record = Record("r2", "Two", 300.0, "r2", None, None, "2026-01-01", link=link)
    playing = PlaybackState(Track("shelf:r2", "Two", 300.0), "playing")
    again = retry(State().put(LibraryState(shelf=(record,))).put(playing), 200.0)
    assert again is not None and again.state[QueueState].retrying == "shelf:r2"
    assert again.effects == (FindAudio("r2", lane="deck.load"),)
