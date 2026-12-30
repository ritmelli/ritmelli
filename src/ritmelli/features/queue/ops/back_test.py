import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.back import back
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State


def test_the_last_track_leaves_the_history_and_the_tracks_before_it_stay() -> None:
    zero, one = Track("mock:zero", "Zero"), Track("mock:one", "One")
    history = State().put(QueueState(history=(zero, one)))
    assert back(history) == (State().put(QueueState(history=(zero,))), one)


@pytest.mark.parametrize("similar", [False, True])
def test_a_song_saved_since_it_left_the_deck_comes_back_as_its_record(
    similar: bool,
) -> None:
    saved = Record("r1", "One", 180.0, "abcdefghijk", None, None, "2026-01-01")
    left = State().put(LibraryState(shelf=(saved,))).put(QueueState())
    one = Track("youtube:abcdefghijk", "One", similar=similar)
    record = Track("shelf:r1", "One", 180.0, similar=similar)
    for deck in (PlaybackState(), PlaybackState(Track("mock:now", "Now"), "playing")):
        start = left.put(deck)
        assert back(start.put(QueueState(history=(one,)))) == (start, record)
