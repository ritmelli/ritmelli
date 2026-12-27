import pytest

from ritmelli.audio.effects import LoadDeck, PrepareTransition
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.near_end import STREAM_DROPPED
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.on_audio_found import audio_found
from ritmelli.features.transition.on_resolved_link_test import LINK
from ritmelli.features.transition.on_resolved_test import FINDING, PLANNING, TWO
from ritmelli.kernel import Outcome, State
from ritmelli.storage.effects import AudioFound, FindAudio

ITEMS = (Entry("q2", "shelf:r2", "Two"),)
FOUND = AudioFound(FindAudio("r2", lane="transition.next"), "memory:shelf:r2")
LOAD = LoadDeck("memory:shelf:r2", 0.0, False, -9.0, "youtube:abcdefghijk")
ON_AIR = Track("youtube:aaaaaaaaaaa", "On air", 300.0)


def test_the_file_of_a_record_prepares_the_next_track_with_its_loudness() -> None:
    queue = QueueState(items=ITEMS)
    state = State().put(LibraryState(shelf=(TWO,))).put(queue).put(FINDING)
    prepared = PrepareTransition(LOAD, lane="transition.plan")
    assert audio_found(state, FOUND) == Outcome(
        state.put(PLANNING), effects=(prepared,)
    )


@pytest.mark.parametrize(
    ("track", "retries", "before"),
    [
        (Track(LINK, "Three", 213.0), 0, 213.0 - STREAM_DROPPED),
        (ON_AIR, 1, 300.0 - STREAM_DROPPED),
        (ON_AIR, 2, None),
    ],
)
def test_an_early_end_on_air_is_a_drop_while_a_new_stream_is_left(
    track: Track, retries: int, before: float | None
) -> None:
    queue = QueueState(
        items=ITEMS, retrying=track.ref if retries else None, retries=retries
    )
    playing = State().put(queue).put(PlaybackState(track, "playing"))
    state = playing.put(LibraryState(shelf=(TWO,))).put(FINDING)
    prepared = PrepareTransition(LOAD, before, lane="transition.plan")
    assert audio_found(state, FOUND).effects == (prepared,)
