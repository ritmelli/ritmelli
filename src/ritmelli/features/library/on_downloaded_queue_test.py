from dataclasses import replace

import pytest

from ritmelli.features.library.delete_in_use_test import PLAN
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.from_youtube_test import ID, LINK, VIDEO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import State
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit

MINE = Record(ID, "Mine", 180.0, ID, "cover", None, "", from_youtube=True)
SONG = Entry("q1", VIDEO, "Page", 200.0, "Page channel", "page")
SURE = replace(SONG, from_youtube=True)
BUSY = Download("mock:two", "download", "x", "running", 0.5, None, None, True, 0.0)
HIT = Hit(VIDEO, "Two", 180.0, "Channel", None)
NEW = ("Two", "Channel", None, True)
KEPT = ("Mine", None, "cover", True)
OTHER = PlaybackState(Track("mock:one", "One"), "playing")
SAME = PlaybackState(Track(VIDEO, "Page"), "playing", anchor=Anchor(0, 0.0))
MIXES = (
    TransitionState(stage="finding", qid="q1"),
    TransitionState(stage="planning", qid="q1"),
    TransitionState(stage="armed", qid="q1", armed=Armed(SURE, PLAN)),
)


def _named(song: Entry | Track) -> tuple[str | bool | None, ...]:
    return song.title, song.channel, song.thumb, song.from_youtube


@pytest.mark.parametrize(
    ("asked", "shelf", "deck", "told"),
    [
        (VIDEO, (), OTHER, NEW),
        (VIDEO, (MINE,), PlaybackState(), KEPT),
        (VIDEO, (), SAME, NEW),
        (VIDEO, (), replace(SAME, status="loading"), NEW),
        (LINK, (MINE,), OTHER, None),
    ],
)
def test_the_record_and_the_ref_asked_decide_for_a_queued_song_whatever_the_deck_plays(
    asked: str,
    shelf: tuple[Record, ...],
    deck: PlaybackState,
    told: tuple[str | bool | None, ...] | None,
) -> None:
    link, sure = replace(SONG, qid="q2", ref=LINK, video=ID), replace(SURE, qid="q3")
    queue = QueueState(items=(SONG, link, sure))
    library = LibraryState(shelf=shelf, downloads=(BUSY,))
    start = State().put(library).put(deck).put(queue).put(MIXES[0])
    left = downloaded(start, Downloaded(DownloadAudio(asked, asked), "a", HIT, ""))
    named = [_named(each) for each in left.state[QueueState].items]
    assert named == [told or _named(SONG), _named(link), told or _named(sure)]
    assert NextChanged() not in left.events


def test_the_mix_of_the_first_song_goes_on_while_the_song_takes_its_new_name() -> None:
    start = State().put(OTHER).put(QueueState(items=(SURE,)))
    ended = Downloaded(DownloadAudio(VIDEO, VIDEO), "a", HIT, "")
    lefts = [downloaded(start.put(each), ended) for each in MIXES]
    kept = [(e.state[TransitionState], e.events, e.effects[1:]) for e in lefts]
    assert kept == [(each, (), ()) for each in MIXES]
    named = [_named(each.state[QueueState].items[0]) for each in lefts]
    assert named == [NEW] * 3
