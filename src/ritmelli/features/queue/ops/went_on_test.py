from dataclasses import replace

from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.keep_trying import keep_trying
from ritmelli.features.queue.ops.keep_trying_test import DOWN, MINE, RETRYING
from ritmelli.features.queue.ops.stream_failed_test import LOADING
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.kernel import State

LINK = "https://example.com/r1"
RECORD = Record("r1", "Saved", 200.0, "r1", None, None, "2026-01-01", link=LINK)
FIRST = Entry("q1", "shelf:r1", "First")
SECOND = Entry("q3", "shelf:r2", "Second")
SHELF = State().put(LibraryState(shelf=(RECORD, replace(RECORD, id="r2"))))


def test_the_next_song_with_a_link_waits_for_the_internet_as_a_video_does() -> None:
    playing = SHELF.put(replace(LOADING, status="playing"))
    went = went_on(playing.put(QueueState(items=(FIRST, SECOND))))
    waiting = Waiting(Track(FIRST.ref, "First", video="r1"), 0.0, 0, FIRST)
    assert went is not None and went.state[QueueState].waiting == waiting


def test_offline_each_saved_song_with_no_file_is_tried_once_and_the_last_waits() -> (
    None
):
    queue = replace(RETRYING, items=(FIRST, MINE, SECOND))
    state, seen = SHELF.put(LOADING).put(queue), list[object]()
    for _ in range(4):
        tried = keep_trying(state, DOWN)
        assert tried is not None
        state = tried.state
        track, left = state[PlaybackState].track, state[QueueState]
        assert track is not None and left.waiting is not None
        seen.append((track.title, left.items, left.waiting.tries))
    assert seen == [
        ("First", (MINE, SECOND), 0),
        ("Second", (FIRST, MINE), 1),
        ("Second", (FIRST, MINE), 2),
        ("Second", (FIRST, MINE), 3),
    ]
