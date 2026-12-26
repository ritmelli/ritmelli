from dataclasses import replace

import pytest

from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit
from ritmelli.storage.effects import AudioFile, SaveShelf

ID = "private-keY"
ADDED = "2000-01-01T00:00:00"
VIDEO = f"youtube:{ID}"
LIVE = f"youtube:https://www.youtube.com/live/{ID}"
HIT = Hit(VIDEO, "Two", 180.0, "Channel", "thumb")
SURE = Record(ID, "Two", 180.0, ID, "thumb", "Channel", ADDED, from_youtube=True)
MINE = replace(SURE, title="Mine", channel=None, thumb="cover")
PAGE = Entry("q1", VIDEO, "Page", 200.0, "Page channel", "page", VIDEO)
LINK = Entry("q2", LIVE, "Live", 200.0, "Page channel", "page", LIVE)
NAMED = Entry("q1", VIDEO, "Mine", 200.0, None, "cover", VIDEO, from_youtube=True)


def test_the_songs_of_a_download_take_its_name_and_the_mix_of_the_first_stays() -> None:
    mix = TransitionState(stage="planning", qid="q1")
    last = Entry("q3", "mock:three", "Three", similar=True)
    queue = QueueState(items=(PAGE, replace(PAGE, qid="q2"), last))
    on_air = PlaybackState(Track("mock:one", "One"), "playing")
    start = State().put(on_air).put(mix).put(queue)
    first = replace(NAMED, title="Two", channel="Channel", thumb="thumb")
    told = replace(queue, items=(first, replace(first, qid="q2"), last))
    event = Downloaded(DownloadAudio(VIDEO, VIDEO), f"{ID}.webm", HIT, ADDED)
    assert downloaded(start, event) == Outcome(
        start.put(LibraryState(shelf=(SURE,))).put(told),
        effects=(SaveShelf((SURE,), (AudioFile(ID, f"{ID}.webm"),)),),
    )


@pytest.mark.parametrize(
    ("asked", "record", "told"),
    [
        (VIDEO, MINE, (NAMED, LINK)),
        (VIDEO, replace(MINE, from_youtube=False), (PAGE, LINK)),
        (LIVE, MINE, (PAGE, LINK)),
    ],
)
def test_the_record_on_the_shelf_and_the_ref_asked_decide_for_a_queued_song(
    asked: str, record: Record, told: tuple[Entry, ...]
) -> None:
    queue, library = QueueState(items=(PAGE, LINK)), LibraryState(shelf=(record,))
    event = Downloaded(DownloadAudio(asked, asked), f"{ID}.webm", HIT, ADDED)
    left = downloaded(State().put(library).put(queue), event).state
    assert left[QueueState].items == told
