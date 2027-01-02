from dataclasses import replace

import pytest

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.retry import retry
from ritmelli.features.queue.state import QueueState
from ritmelli.features.transition.state import DeckChanged, TransitionState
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


def test_a_drop_keeps_what_was_read_of_the_next_song_while_the_stream_is_asked() -> (
    None
):
    start = State().put(PlaybackState(DROPPED, "playing"))
    read, armed = TransitionState(stage="planning"), TransitionState(stage="armed")
    dropped = retry(start, 200.0)
    assert dropped and dropped.events == (DeckChanged(moved=True),)
    kept = replace(dropped, state=dropped.state.put(read), events=())
    assert retry(start.put(read), 200.0) == kept
    planned = replace(dropped, state=dropped.state.put(armed))
    assert retry(start.put(armed), 200.0) == planned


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


def test_a_dropped_stream_of_a_song_saved_since_goes_on_from_its_file() -> None:
    record = Record("R1", "One", 300.0, "aaaaaaaaaaa", None, None, "2026-01-01")
    library = LibraryState(shelf=(record,), listen_ref=VIDEO, listen_left=0.0)
    for similar in (False, True):
        track = replace(DROPPED, similar=similar)
        deck = PlaybackState(track, "playing", repeat=True)
        again = retry(State().put(library).put(deck), 200.0)
        assert again is not None
        assert again.effects == (FindAudio("R1", lane="deck.load"),)
        loaded = again.state[PlaybackState]
        assert loaded.track == replace(track, ref="shelf:R1")
        assert (loaded.anchor, loaded.repeat) == (Anchor(0, 200.0), True)
        assert again.state[LibraryState] == replace(library, listen_ref="shelf:R1")
        assert again.state[QueueState].retries == 1
