from dataclasses import replace

import pytest

from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.from_youtube_test import ID, LINK, VIDEO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import State
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit

MINE = Record(ID, "Mine", 180.0, ID, "cover", None, "", from_youtube=True)
PAGE = ("Page", "Page channel", "page", False)
NEW = ("Two", "Channel", None, True)
KEPT = ("Mine", None, "cover", True)
OTHER = PlaybackState(Track("mock:one", "One"), "playing")
SAME = PlaybackState(Track(VIDEO, "Page"), "playing", anchor=Anchor(0, 0.0))


@pytest.mark.parametrize(
    ("asked", "shelf", "deck", "told"),
    [
        (VIDEO, (), OTHER, NEW),
        (VIDEO, (MINE,), PlaybackState(), KEPT),
        (VIDEO, (), SAME, NEW),
        (VIDEO, (), replace(SAME, status="loading"), NEW),
        (LINK, (MINE,), OTHER, PAGE),
    ],
)
def test_the_record_and_the_ref_asked_decide_for_a_queued_song_whatever_the_deck_plays(
    asked: str,
    shelf: tuple[Record, ...],
    deck: PlaybackState,
    told: tuple[str | bool | None, ...],
) -> None:
    song = Entry("q1", VIDEO, "Page", 200.0, "Page channel", "page")
    queue = QueueState(items=(song, replace(song, qid="q2", ref=LINK, video=ID)))
    start = State().put(LibraryState(shelf=shelf)).put(deck).put(queue)
    start = start.put(TransitionState(stage="finding", qid="q1"))
    hit = Hit(VIDEO, "Two", 180.0, "Channel", None)
    left = downloaded(start, Downloaded(DownloadAudio(asked, asked), "a", hit, ""))
    items = left.state[QueueState].items
    named = [(e.title, e.channel, e.thumb, e.from_youtube) for e in items]
    assert (named, NextChanged() in left.events) == ([told, PAGE], False)
