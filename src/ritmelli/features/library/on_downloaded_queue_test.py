from dataclasses import replace

import pytest

from ritmelli.features.library.delete_in_use_test import PLAN
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.ops.from_youtube_test import ID, LINK, VIDEO
from ritmelli.features.queue.state import ChannelWanted, Entry, QueueState
from ritmelli.features.transition.state import Armed, NextChanged, TransitionState
from ritmelli.kernel import State
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit

MINE = Record(ID, "Mine", 180.0, ID, "cover", None, "", from_youtube=True)
SONG = Entry("q1", VIDEO, "Page", 200.0, "Page channel", "page")
SURE = replace(SONG, from_youtube=True)
BUSY = Download("mock:two", "download", "x", "running", 0.5, None, None, True, 0.0)
HIT = Hit(VIDEO, "Two", 180.0, "Channel", None)
BARE = replace(HIT, channel=None)
NEW = ("Two", "Channel", None, True)
MUTE = ("Two", None, None, True)
KEPT = ("Mine", None, "cover", True)
OTHER = PlaybackState(Track("mock:one", "One"), "playing")
SAME = PlaybackState(Track(VIDEO, "Page"), "playing", anchor=Anchor(0, 0.0))
MIXES = (
    TransitionState(stage="finding", qid="q1"),
    TransitionState(),
    TransitionState(stage="waiting"),
    TransitionState(stage="due"),
    TransitionState(stage="overlap"),
    TransitionState(stage="planning", qid="q1"),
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


def test_the_mix_of_the_first_song_goes_on_and_only_a_channel_it_lost_is_asked() -> (
    None
):
    unnamed, link = replace(SURE, channel=None), replace(SONG, ref=LINK, channel=None)
    paused, ended = replace(OTHER, status="paused"), replace(OTHER, status="ended")
    blank, wanted = replace(HIT, title="Two - Topic", channel=""), (ChannelWanted(),)
    cases = (
        ((SURE,), (), OTHER, HIT, NEW, ()),
        ((SURE,), (), OTHER, BARE, MUTE, wanted),
        ((SONG,), (), OTHER, blank, ("Two - Topic", "", None, True), wanted),
        ((SURE,), (MINE,), paused, HIT, KEPT, wanted),
        ((unnamed,), (), ended, BARE, MUTE, ()),
        ((unnamed,), (), OTHER, HIT, NEW, ()),
        ((link, replace(SURE, qid="q2")), (), OTHER, BARE, MUTE, ()),
    )
    for items, shelf, deck, hit, told, asked in cases:
        library = LibraryState(shelf=shelf, youtube_down=deck is paused)
        start = State().put(library).put(deck).put(QueueState(items=items))
        event = Downloaded(DownloadAudio(VIDEO, VIDEO), "a", hit, "")
        armed = TransitionState(stage="armed", qid="q1", armed=Armed(items[0], PLAN))
        mixes, asks = (*MIXES, armed), (*[()] * 5, asked, asked)
        lefts = [downloaded(start.put(each), event) for each in mixes]
        kept = [(e.state[TransitionState], e.events, e.effects[1:]) for e in lefts]
        assert kept == [(*each, ()) for each in zip(mixes, asks, strict=True)]
        named = [_named(each.state[QueueState].items[-1]) for each in lefts]
        assert named == [told] * 7
