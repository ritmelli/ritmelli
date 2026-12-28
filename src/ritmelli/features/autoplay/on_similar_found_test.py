from dataclasses import replace

from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack, VideoTempo
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.advance import advance
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import (
    AlbumTrack,
    FindAlbumTrack,
    FindSimilar,
    Hit,
    Similar,
    SimilarFound,
)

ASKED = FindSimilar("youtube:seed0000000", 50, 60.0, 600.0, lane="autoplay.similar")
ADDED = "2026-01-01T00:00:00+00:00"
RECORD = Record("r1", "One", 200.0, "onshelf0000", None, None, ADDED)
MINE = Entry("q1", "shelf:r1", "One")
TAIL = (
    Entry("q2", "mock:two", "Two", similar=True),
    Entry("q3", "mock:three", "Three", similar=True),
    Entry("q4", "mock:four", "Four", similar=True),
)
VIDEOS = ("onshelf0000", "refused0000", "played00000", "fits0000001", "fits0000002")


def similar(video: str, kind: str | None = "song", /) -> Similar:
    return Similar(Hit(f"youtube:{video}", video, 200.0, "Channel", None), kind)


def entry(qid: str, video: str, kind: str | None = "song", /) -> Entry:
    ref = f"youtube:{video}"
    return Entry(qid, ref, video, 200.0, "Channel", similar=True, kind=kind)


FOUND = SimilarFound(ASKED, tuple(map(similar, (*VIDEOS, "past0000003"))))


def test_only_the_room_left_in_the_queue_of_now_goes_in_and_no_left_out_one() -> None:
    played = ("youtube:played00000",)
    queue = QueueState(items=(MINE, *TAIL), played=played, next_qid=5)
    autoplay = AutoplayState(refused=("youtube:refused0000",))
    start = State().put(LibraryState(shelf=(RECORD,))).put(autoplay).put(queue)
    added = (entry("q5", "fits0000001"), entry("q6", "fits0000002"))
    filled = QueueState(items=(MINE, *TAIL, *added), played=played, next_qid=7)
    listed = start.put(replace(autoplay, found=FOUND.tracks[1:], found_of=ASKED.ref))
    assert similar_found(start, FOUND) == Outcome(listed.put(filled))
    deck = listed.put(PlaybackState(Track("youtube:fits0000001", "One"), "loading"))
    later = (entry("q5", "fits0000002"), entry("q6", "past0000003"))
    after = QueueState(items=(MINE, *TAIL, *later), played=played, next_qid=7)
    assert similar_found(deck, FOUND) == Outcome(deck.put(after))
    pending = AutoplayState(found_of=ASKED.ref, asking_similar=True)
    url = "https://youtube.com/live/fits0000001"
    link = Entry("q1", f"youtube:{url}", url, video="fits0000001")
    moved = advance(State().put(pending).put(QueueState((link,))))
    assert moved
    loading = moved[0]
    deck = loading[PlaybackState]
    assert deck.track and deck.track.video == "fits0000001"
    seed = AutoplayState(found_of="youtube:fits0000001", seed_title=url)
    assert similar_found(loading, FOUND) == Outcome(loading.put(seed))
    named = replace(deck, track=replace(deck.track, title="Named"))
    for ready in (named, replace(deck, starting=False)):
        assert similar_found(loading.put(ready), FOUND).effects


def test_a_clip_that_came_in_or_waits_in_the_next_hour_asks_its_album_track() -> None:
    clip, past = similar("clip0000001", "video"), similar("past0000003", "video")
    known, failed = similar("known000001", "video"), similar("failed00001", "video")
    tracks = (clip, similar("song0000001"), past, known, failed)
    looked_up = (VideoAlbumTrack(known.hit.ref, None),)
    answered = AutoplayState(looked_up=looked_up, failed_lookups=(failed,))
    start = State().put(QueueState(items=TAIL, next_qid=5)).put(answered)
    added = (entry("q5", "clip0000001", "video"), entry("q6", "song0000001"))
    filled = start.put(QueueState(items=(*TAIL, *added), next_qid=7))
    asked = (FindAlbumTrack(clip.hit, "video"), FindAlbumTrack(past.hit, "video"))
    found = SimilarFound(ASKED, tracks)
    listed = filled.put(replace(answered, found=tracks, found_of=ASKED.ref))
    looking = (clip.hit.ref, past.hit.ref)
    listed = listed.put(replace(listed[AutoplayState], looking_up=looking))
    assert similar_found(start, found) == Outcome(listed, effects=asked)


def test_a_video_looked_up_before_takes_its_answer_and_only_a_new_one_asks() -> None:
    album = AlbumTrack("youtube:album000001", "Song", "Artist", None, 238.0)
    looked_up = (
        VideoAlbumTrack("youtube:clip0000001", album),
        VideoAlbumTrack("youtube:clip0000002", None),
        VideoAlbumTrack("youtube:clip0000004", album),
    )
    clips = ("clip0000001", "clip0000002", "clip0000003", "clip0000004")
    tracks = tuple(similar(video, "video") for video in clips)
    start = (
        State()
        .put(QueueState(items=TAIL[:1], next_qid=5))
        .put(AutoplayState(looked_up=looked_up))
    )
    swapped = Entry("q5", album.ref, "Song", 238.0, "Artist", similar=True, kind="song")
    added = (swapped, entry("q6", clips[1], "video"), entry("q7", clips[2], "video"))
    filled = QueueState(items=(TAIL[0], *added), next_qid=8)
    autoplay = AutoplayState(found=tracks, found_of=ASKED.ref, looked_up=looked_up)
    autoplay = replace(autoplay, looking_up=(tracks[2].hit.ref,))
    asked = (FindAlbumTrack(tracks[2].hit, "video"),)
    after = start.put(filled).put(autoplay)
    found = SimilarFound(ASKED, tracks)
    assert similar_found(start, found) == Outcome(after, effects=asked)


def test_a_clip_whose_lookup_failed_goes_in_and_waits_to_be_asked_again() -> None:
    clip = similar("clip0000001", "video")
    queue = State().put(QueueState(items=TAIL, next_qid=5))
    start = queue.put(AutoplayState(failed_lookups=(clip,)))
    filled = QueueState(items=(*TAIL, entry("q5", "clip0000001", "video")), next_qid=6)
    listed = AutoplayState(found=(clip,), found_of=ASKED.ref, failed_lookups=(clip,))
    found = SimilarFound(ASKED, (clip,))
    assert similar_found(start, found) == Outcome(start.put(filled).put(listed))


def test_the_similar_tracks_measured_before_go_in_by_tempo() -> None:
    deck = PlaybackState(Track("youtube:seed0000000", "Deck"), "playing")
    bpms = {"seed0000000": 100.0, "fits0000001": 140.0, "fits0000002": 101.0}
    analyzed = tuple(
        VideoTempo(f"youtube:{video}", Tempo(bpm, bpm)) for video, bpm in bpms.items()
    )
    start = State().put(deck).put(AutoplayState(analyzed=analyzed))
    tracks = (similar("fits0000001"), similar("fits0000002"))
    slow = replace(entry("q0", "fits0000002"), tempo=Tempo(101.0, 101.0))
    fast = replace(entry("q1", "fits0000001"), tempo=Tempo(140.0, 140.0))
    filled = start.put(QueueState(items=(slow, fast), next_qid=2))
    listed = filled.put(
        AutoplayState(found=tracks, found_of=ASKED.ref, analyzed=analyzed)
    )
    found = SimilarFound(ASKED, tracks)
    assert similar_found(start, found) == Outcome(listed, events=(NextChanged(),))


def test_with_autoplay_off_the_answer_does_not_go_in() -> None:
    start = State().put(AutoplayState(on=False, asking_similar=True))
    assert similar_found(start, FOUND) == Outcome(State().put(AutoplayState(on=False)))
