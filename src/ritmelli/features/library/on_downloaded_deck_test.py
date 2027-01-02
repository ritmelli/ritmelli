from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.on_downloaded import downloaded
from ritmelli.features.library.on_downloaded_test import ADDED, RECORD, TWO
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.state import DeckAsked, Entry, QueueState
from ritmelli.features.transition.state import NextChanged, TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import DownloadAudio, Downloaded, Hit
from ritmelli.storage.effects import AudioFile, SaveShelf

SAVED = SaveShelf((RECORD,), (AudioFile("two", "two.mock"),), ended=("mock:two",))


def test_an_ended_deck_of_the_downloaded_track_does_not_reload() -> None:
    deck = PlaybackState(Track("mock:two", "Two"), "ended", anchor=Anchor(0, 30.0))
    start = State().put(deck)
    assert downloaded(start, TWO) == Outcome(
        start.put(LibraryState(shelf=(RECORD,))),
        effects=(SAVED,),
    )


def test_a_deck_paused_while_it_waits_for_the_file_asks_for_its_record_paused() -> None:
    track = Track("mock:two", "Two")
    deck = PlaybackState(track, "paused", anchor=Anchor(0, 30.0), starting=True)
    start = State().put(deck)
    record = Track("shelf:two", "Two", 180.0, "Mock")
    assert downloaded(start, TWO) == Outcome(
        start.put(LibraryState(shelf=(RECORD,))),
        effects=(SAVED,),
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
        .put(replace(seed, seed_title="Mine", left_out_songs=("channel mine",)))
        .put(QueueState()),
        effects=(SaveShelf((mine,), (AudioFile(vid, "b.webm"),), ended=(ref,)),),
        events=(DeckAsked(track, 0.0, False),),
    )


def test_a_download_that_ended_says_youtube_is_up_again() -> None:
    start = State().put(LibraryState(youtube_down=True))
    assert downloaded(start, TWO) == Outcome(
        State().put(LibraryState(shelf=(RECORD,))),
        effects=(SAVED,),
    )


def test_a_download_names_a_chosen_seed_or_starts_an_unresolved_live_radio() -> None:
    vid, live = "youtube:bbbbbbbbbbb", "youtube:https://youtube.com/live/bbbbbbbbbbb"
    hit = Hit(vid, "Song Two", 180.0, "Channel", "thumb")
    ev = Downloaded(DownloadAudio(vid, vid), "b.webm", hit, ADDED)
    lv = Downloaded(DownloadAudio(live, live), "b.webm", hit, ADDED)
    seed = AutoplayState(found_of=vid, seed_title="Old")
    other = AutoplayState(found_of="youtube:other000001", seed_title="Old")
    other_song = Entry("q1", "youtube:similar0001", "S", similar=True)
    clip = Entry("q2", "youtube:similar0002", "Song Two (Clip)", similar=True)
    tail = QueueState(items=(other_song, clip))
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
    got = [(o.state[AutoplayState].seed_title, o.state[QueueState].items) for o in out]
    kept, new = ("Old", tail.items), ("Song Two", ())
    assert got == [("Song Two", (other_song,)), *[kept] * 4, *[new] * 3, kept]
    moved = [NextChanged() in each.events for each in out]
    assert moved == [*[False] * 5, *[True] * 3, False]


def test_a_download_that_ends_leaves_the_transition_to_its_song_as_it_is() -> None:
    ref, link = "youtube:bbbbbbbbbbb", "youtube:https://example.com/two"
    two = Hit(ref, "Two", 180.0, "Mock", None)
    other = Hit("youtube:ccccccccccc", "Other", 180.0, "Mock", None)
    ends = [
        Downloaded(DownloadAudio(asked, asked), "x.webm", hit, ADDED)
        for asked, hit in ((ref, two), (link, two), (other.ref, other))
    ]
    deck = PlaybackState(Track("mock:deck", "Deck", 90.0), "playing")
    for similar in (False, True):
        entry = Entry("q2", ref, "Two", 180.0, similar=similar)
        for stage in ("finding", "planning", "armed", "overlap"):
            coming = State().put(TransitionState(stage=stage, qid="q2"))
            start = coming.put(QueueState(items=(entry,))).put(deck)
            for event in ends:
                done = downloaded(start, event)
                assert (done.events, len(done.effects)) == ((), 1)
                assert done.state.put(LibraryState()) == start.put(LibraryState())
