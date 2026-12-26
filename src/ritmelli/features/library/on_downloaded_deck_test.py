from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import DeckAsked, Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit
from ritmelli.storage.effects import AudioFile, SaveShelf

ADDED = "2000-01-01T00:00:00"
HIT = Hit("mock:two", "Two", 180.0, "Mock", None)
TWO = Downloaded(DownloadAudio("mock:two", "mock:two"), "two.mock", HIT, ADDED)
RECORD = Record("two", "Two", 180.0, None, None, "Mock", ADDED)


def test_an_ended_deck_of_the_downloaded_track_does_not_reload() -> None:
    deck = PlaybackState(Track("mock:two", "Two"), "ended", anchor=Anchor(0, 30.0))
    start = State().put(deck)
    assert downloaded(start, TWO) == Outcome(
        start.put(LibraryState(shelf=(RECORD,))),
        effects=(SaveShelf((RECORD,), (AudioFile("two", "two.mock"),)),),
    )


def test_a_deck_paused_while_it_waits_for_the_file_asks_for_its_record_paused() -> None:
    track = Track("mock:two", "Two")
    deck = PlaybackState(track, "paused", anchor=Anchor(0, 30.0), starting=True)
    start = State().put(deck)
    record = Track("shelf:two", "Two", 180.0, "Mock")
    assert downloaded(start, TWO) == Outcome(
        start.put(LibraryState(shelf=(RECORD,))),
        effects=(SaveShelf((RECORD,), (AudioFile("two", "two.mock"),)),),
        events=(DeckAsked(record, 30.0, False, paused=True),),
    )


def test_a_link_of_a_video_on_the_shelf_plays_the_record_under_its_own_title() -> None:
    vid, live = "bbbbbbbbbbb", "https://www.youtube.com/live/bbbbbbbbbbb?si=deck"
    ref = f"youtube:{live}"
    mine = Record(vid, "Mine", 180.0, vid, None, "Channel", ADDED)
    asked = Download(ref, "download", live, "running", 0.5, None, None, True, 0.0)
    at = Anchor(0, 0.0)
    deck = PlaybackState(Track(ref, live), "loading", anchor=at, starting=True)
    seed = AutoplayState(found_of=f"youtube:{vid}", seed_title=live)
    start = State().put(LibraryState(shelf=(mine,), downloads=(asked,)))
    hit = Hit(f"youtube:{vid}", "Two", 180.0, "Channel", None)
    event = Downloaded(DownloadAudio(ref, ref), "b.webm", hit, ADDED)
    done = replace(asked, status="done", progress=1.0, record_id=vid, label="Mine")
    track = Track(f"shelf:{vid}", "Mine", 180.0, "Channel", video=live)
    assert downloaded(start.put(deck).put(seed), event) == Outcome(
        start.put(LibraryState(shelf=(mine,), downloads=(done,)))
        .put(deck)
        .put(replace(seed, seed_title="Mine")),
        effects=(SaveShelf((mine,), (AudioFile(vid, "b.webm"),)),),
        events=(DeckAsked(track, 0.0, False),),
    )


def test_a_record_is_sure_by_the_id_asked_and_the_deck_never_more_than_it() -> None:
    vid = "private-keY"
    ref, link = f"youtube:{vid}", f"youtube:https://example.com/video/{vid}"
    plain = Record(vid, "Two", 180.0, vid, None, None, ADDED)
    sure = replace(plain, from_youtube=True)
    mine = Track(f"shelf:{vid}", "Two", from_youtube=True)
    other, unsure = replace(mine, ref="shelf:one"), replace(mine, from_youtube=False)
    cases = (
        (ref, (), mine, True, True),
        (ref, (), unsure, True, False),
        (link, (), mine, False, False),
        (link, (), other, False, True),
        ("youtube:abcdefghijk", (), other, False, True),
        (ref, (plain,), unsure, False, False),
        (link, (sure,), mine, True, True),
    )
    for asked, shelf, track, *told in cases:
        start = State().put(LibraryState(shelf=shelf)).put(PlaybackState(track))
        hit = Hit(ref, "Two", 180.0, "Channel", None)
        event = Downloaded(DownloadAudio(asked, asked), f"{vid}.mp3", hit, ADDED)
        left = downloaded(start, event).state
        (record,), deck = left[LibraryState].shelf, left[PlaybackState].track
        assert [record.from_youtube, deck and deck.from_youtube] == told


def test_a_download_that_ended_says_youtube_is_up_again() -> None:
    start = State().put(LibraryState(youtube_down=True))
    assert downloaded(start, TWO) == Outcome(
        State().put(LibraryState(shelf=(RECORD,))),
        effects=(SaveShelf((RECORD,), (AudioFile("two", "two.mock"),)),),
    )


def test_a_download_updates_a_chosen_seed_or_starts_an_unresolved_live_radio() -> None:
    vid, live = "youtube:bbbbbbbbbbb", "youtube:https://youtube.com/live/bbbbbbbbbbb"
    hit = Hit(vid, "Two", 180.0, "Channel", "thumb")
    ev = Downloaded(DownloadAudio(vid, vid), "b.webm", hit, ADDED)
    lv = Downloaded(DownloadAudio(live, live), "b.webm", hit, ADDED)
    seed = AutoplayState(found_of=vid, seed_title="Old")
    other = AutoplayState(found_of="youtube:other000001", seed_title="Old")
    tail = QueueState(items=(Entry("q1", "youtube:similar0001", "S", similar=True),))
    at = Anchor(0, 0.0)
    loading = PlaybackState(Track(live, "L"), "loading", anchor=at, starting=True)
    cases = (
        (ev, seed, PlaybackState(Track(vid, "u"), "playing")),
        (ev, seed, PlaybackState(Track(vid, "u", similar=True), "playing")),
        (ev, other, PlaybackState(Track(vid, "u"), "playing")),
        (ev, seed, PlaybackState(Track("mock:one", "One"), "playing")),
        (ev, seed, PlaybackState()),
        (lv, other, loading),
        (lv, other, PlaybackState(Track(live, "L"), "playing")),
        (lv, other, PlaybackState(Track(live, "L"), "ended")),
        (lv, other, PlaybackState(Track(live, "L", video="bbbbbbbbbbb"), "playing")),
    )
    out = [downloaded(State().put(a).put(tail).put(d), e) for e, a, d in cases]
    got = [(o.state[AutoplayState].seed_title, NextChanged() in o.events) for o in out]
    want = [("Two", False), *[("Old", False)] * 4, *[("Two", True)] * 3, ("Old", False)]
    assert got == want
