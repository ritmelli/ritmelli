from dataclasses import replace
from itertools import product

import pytest

from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.delete_in_use_test import PLAN
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.state import (
    Download,
    LibraryState,
    Record,
    Tempo,
    VideoLoudness,
)
from ritmelli.features.playback.state import (
    Anchor,
    PlaybackState,
    QuickSound,
    SwapAsked,
    Track,
)
from ritmelli.features.queue.ops.from_youtube_test import HEARD, ID, LINK, USED, VIDEO
from ritmelli.features.queue.state import ChannelWanted, DeckAsked, Entry, QueueState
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
PAUSED = replace(OTHER, status="paused")
DECKS = (
    (OTHER, ()),
    (PAUSED, ()),
    (replace(OTHER, status="ended"), ()),
    (replace(OTHER, status="loading"), ()),
    (PlaybackState(), ()),
    (SAME, (SwapAsked,)),
    (replace(SAME, status="loading", starting=True), (DeckAsked,)),
    (replace(SAME, status="loading"), (DeckAsked, SwapAsked)),
    (replace(SAME, status="paused", starting=True), (DeckAsked,)),
)
MIXES = (
    TransitionState(stage="finding", qid="q1"),
    TransitionState(),
    TransitionState(stage="waiting"),
    TransitionState(stage="due"),
    TransitionState(stage="overlap"),
    TransitionState(stage="planning", qid="q1"),
)
AWAY = "abcdefghijk"
TEMPO = Tempo(127.46, None)
REST = (
    replace(SURE, qid="q8", ref=f"youtube:{AWAY}", channel=None),
    replace(SURE, qid="q9", similar=True, kind="song", seed_title="One"),
)


def _library_in_use(library: LibraryState, /) -> LibraryState:
    shelf, down = library.shelf, library.youtube_down
    names = [{"title": e.title, "channel": e.channel, "thumb": e.thumb} for e in shelf]
    mine = (replace(MINE, id=AWAY), *(replace(HEARD, **each) for each in names))
    used = replace(library, shelf=mine, downloads=(replace(BUSY, id=VIDEO), BUSY))
    used = replace(used, youtube_down=not down, unread=("a",), channels_asked=(VIDEO,))
    used = replace(used, listen_ref=VIDEO, listen_from=1.0, listen_left=1.0)
    loudness = (VideoLoudness(VIDEO, -9.0),)
    return replace(used, analyzed=(ID,), analyzing=ID, loudness=loudness)


def _deck_in_use(deck: PlaybackState, /) -> PlaybackState:
    told = {"duration": 240.0, "channel": "Its own", "thumb": "its own", "tempo": TEMPO}
    more = {"video": AWAY, "similar": True, "seed_title": "One", "from_youtube": True}
    track, on_top = deck.track, (QuickSound("shelf:a", "A", 1),)
    used = replace(deck, track=track and replace(track, **told, **more), on_top=on_top)
    used = replace(used, repeat=True, anchor=Anchor(9, 9.0), gain_db=-6.0)
    return replace(used, load_sent=True, next_play=2)


def _in_use(state: State, /) -> State:
    asked = {"duration": None, "job": VIDEO, "video": ID, "pinned": True}
    more = {"tempo": TEMPO, "album_title": "Album", "album_artist": "Band"}
    songs = [replace(each, **asked, **more) for each in state[QueueState].items]
    autoplay = AutoplayState(on=False, refused=(ID,), left_out_songs=("one",))
    autoplay = replace(autoplay, found_of=VIDEO, last_similar=AWAY, asking_similar=True)
    autoplay = replace(autoplay, analyzed=(VideoTempo(VIDEO, TEMPO),), analyzing=ID)
    autoplay = replace(autoplay, looking_up=(ID,), settled=True, counted=VIDEO)
    autoplay = replace(autoplay, analyzing_duration=180.0, seed_title="One")
    mix = replace(state[TransitionState], coming=PLAN, done=PLAN, burst="changed")
    state = state.put(autoplay).put(mix).put(replace(USED, items=(*songs, *REST)))
    state = state.put(_library_in_use(state[LibraryState]))
    return state.put(_deck_in_use(state[PlaybackState]))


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
    event = Downloaded(DownloadAudio(asked, asked), "a", HIT, "")
    first = (told or _named(SONG), _named(link), told or _named(sure))
    for begun in (start, _in_use(start)):
        left = downloaded(begun, event)
        named = [_named(each) for each in left.state[QueueState].items]
        assert named == [*first, *map(_named, begun[QueueState].items[3:])]
        assert NextChanged() not in left.events


def test_the_mix_of_the_first_song_goes_on_and_only_a_channel_it_lost_is_asked() -> (
    None
):
    unnamed, link = replace(SURE, channel=None), replace(SONG, ref=LINK, channel=None)
    pasted = replace(SURE, title=f"https://youtu.be/{ID}")
    alike = replace(SURE, title="Two", thumb=None)
    link_only, covered = replace(pasted, channel=None), replace(BARE, thumb="its cover")
    blank, wanted = replace(HIT, title="Two - Topic", channel=""), (ChannelWanted(),)
    cases = (
        ((SURE,), (), HIT, NEW, ()),
        ((SURE,), (), BARE, MUTE, wanted),
        ((SONG,), (), blank, ("Two - Topic", "", None, True), wanted),
        ((SURE,), (MINE,), HIT, KEPT, wanted),
        ((SURE,), (MINE, replace(MINE, id=AWAY)), HIT, KEPT, wanted),
        ((pasted,), (), BARE, MUTE, wanted),
        ((alike,), (), BARE, MUTE, wanted),
        ((SURE,), (), covered, ("Two", None, "its cover", True), wanted),
        ((unnamed,), (), BARE, MUTE, ()),
        ((unnamed,), (), HIT, NEW, ()),
        ((replace(alike, channel=None),), (), BARE, MUTE, ()),
        ((link_only,), (MINE,), covered, KEPT, ()),
        ((link, replace(SURE, qid="q2")), (), BARE, MUTE, ()),
    )
    for case, (deck, files), in_use in product(cases, DECKS, (False, True)):
        items, shelf, hit, told, asked = case
        library = LibraryState(shelf=shelf, youtube_down=deck is PAUSED)
        start = State().put(library).put(deck).put(QueueState(items=items))
        event = Downloaded(DownloadAudio(VIDEO, VIDEO), "a", hit, "")
        armed = TransitionState(stage="armed", qid="q1", armed=Armed(items[0], PLAN))
        starts = [start.put(each) for each in (*MIXES, armed)]
        if in_use:
            event = replace(event, hit=replace(hit, duration=None), added="2026")
            starts = [_in_use(each) for each in starts]
        lefts = [downloaded(each, event) for each in starts]
        assert all(isinstance(each.events[0], files) for each in lefts if files)
        kept = [
            (e.state[TransitionState], e.events[bool(files) :], e.effects[1:])
            for e in lefts
        ]
        asks = (*[()] * 5, asked, asked)
        mixes = [each[TransitionState] for each in starts]
        assert kept == [(*each, ()) for each in zip(mixes, asks, strict=True)]
        last = len(items) - 1
        named = [_named(each.state[QueueState].items[last]) for each in lefts]
        assert named == [told] * 7
