from dataclasses import replace

import pytest

from ritmelli.features.autoplay.on_album_track_found_test import LAST, OTHER
from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.autoplay.ops.swap_test import CAME_BACK, FOUND, TRACK
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.kernel import State

TITLE = "A Song with a Long Name, Pt. 2"
ARTIST = "The Band with a Long Name - Topic"
LONG = replace(TRACK, title=TITLE, artist=ARTIST, duration=238.64)
ALBUM = Entry("q3", "youtube:Album", TITLE, 238.64, ARTIST, " Cover.jpg ", similar=True)
NEVER_PLAYED = replace(
    FOUND, tempo=None, title="Mine", album_title="Mine", album_artist="Singer"
)
BACK_WITH_NO_NAMES = replace(CAME_BACK, tempo=None)
BACK_AND_RENAMED = replace(NEVER_PLAYED, kind=None, video="Clip0000001")
NO_ARTIST = replace(BACK_AND_RENAMED, album_artist=None)
SAME_TITLE = replace(BACK_AND_RENAMED, title=TITLE, album_title=TITLE)
PINNED = replace(BACK_AND_RENAMED, kind="video", pinned=True, seed_title="Seed")
LITTLE_KNOWN = replace(
    BACK_AND_RENAMED, ref="mock:clip", duration=None, channel=None, thumb=None
)
BUSY_QUEUE = QueueState(
    shuffle=True,
    built_order=("q3", "q4"),
    stopped_empty=True,
    next_qid=5,
    seed=7,
    retrying="q3",
    retries=2,
    waiting=Waiting(Track("mock:next", "Next"), 1.5),
)
DECK = PlaybackState(Track("mock:deck", "Deck"), "playing")
BUSY = State().put(DECK).put(AutoplayState(on=False)).put(BUSY_QUEUE)


@pytest.mark.parametrize(
    ("start", "before", "clip", "after"),
    [
        (State(), (), NEVER_PLAYED, (OTHER,)),
        (State(), (), BACK_WITH_NO_NAMES, ()),
        (State(), (OTHER,), NO_ARTIST, (LAST,)),
        (State(), (), SAME_TITLE, ()),
        (State(), (OTHER,), PINNED, ()),
        (BUSY, (), LITTLE_KNOWN, (LAST,)),
    ],
)
def test_a_clip_with_no_tempo_yet_leaves_only_its_place_to_the_album_track(
    start: State, before: tuple[Entry, ...], clip: Entry, after: tuple[Entry, ...]
) -> None:
    def queued(entry: Entry) -> State:
        return start.put(replace(start[QueueState], items=(*before, entry, *after)))

    placed = replace(ALBUM, kind="song", pinned=clip.pinned, seed_title=clip.seed_title)
    assert swap(queued(clip), clip.ref, LONG) == queued(placed)
