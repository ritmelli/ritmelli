from dataclasses import replace

import pytest

from ritmelli.audio.effects import Plan
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.renamed import renamed
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import Armed, TransitionState
from ritmelli.kernel import State

ADDED = "2000-01-01T00:00:00"
VIDEO = "aaaaaaaaaaa"
SAME_VIDEO = Record("r2", "One again", 200.0, VIDEO, None, None, ADDED)
EDITED = replace(
    SAME_VIDEO, id="r1", title="Uno", album_title="Uno, live", album_artist="Singer"
)
START = State().put(LibraryState(shelf=(EDITED, SAME_VIDEO)))
PLAN = Plan(False, 0, 0, 0, 1, 0, 0, 0, 8, 8, 0, 1, 8, None, None, None, None)
TRACK = Track(
    "shelf:r1", "One", tempo=Tempo(98.0, 100.0), similar=True, seed_title="One"
)
ENTRY = Entry("q1", "shelf:r1", "One", similar=True, seed_title="One")
IN_ALBUM = replace(ENTRY, album_title="One, live", album_artist="Band")
SEARCHED = Entry("q2", f"youtube:{VIDEO}", "One (Video)")
LINK = Entry("q3", f"youtube:https://youtu.be/{VIDEO}?si=deck", "One", video=VIDEO)
NEW_TRACK = replace(TRACK, title="Uno")


def _named(entry: Entry) -> Entry:
    return replace(entry, title="Uno", album_title="Uno, live", album_artist="Singer")


@pytest.mark.parametrize(
    ("copy", "named"),
    [
        (PlaybackState(TRACK, "playing"), PlaybackState(NEW_TRACK, "playing")),
        (QueueState(items=(IN_ALBUM,)), QueueState(items=(_named(ENTRY),))),
        (QueueState(history=(TRACK,)), QueueState(history=(NEW_TRACK,))),
        (
            TransitionState(stage="armed", armed=Armed(ENTRY, PLAN)),
            TransitionState(stage="armed", armed=Armed(_named(ENTRY), PLAN)),
        ),
        (
            QueueState(items=(SEARCHED, LINK)),
            QueueState(items=(_named(SEARCHED), _named(LINK))),
        ),
    ],
)
def test_each_copy_of_the_record_or_of_its_video_takes_the_names_of_the_record(
    copy: PlaybackState | QueueState | TransitionState,
    named: PlaybackState | QueueState | TransitionState,
) -> None:
    assert renamed(START.put(copy), EDITED) == START.put(named)


def test_another_song_and_another_record_of_the_same_video_keep_their_names() -> None:
    other = Entry("q1", "youtube:bbbbbbbbbbb", "Two", album_title="Two, live")
    again = Entry("q2", "shelf:r2", "One again")
    start = START.put(QueueState(items=(other, again)))
    assert renamed(start, EDITED) == start
