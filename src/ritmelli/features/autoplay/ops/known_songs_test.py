from dataclasses import replace

from ritmelli.features.autoplay.ops import ask_album_tracks
from ritmelli.features.autoplay.ops.known_songs import known_songs
from ritmelli.features.autoplay.ops.swap_test import CASED, CLIP, HEAD, SAVED, TRACK
from ritmelli.features.autoplay.ops.unanswered import unanswered
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import FindAlbumTrack, Hit, Similar

BACK = replace(HEAD, kind=None)
STREAM = replace(BACK, ref=CLIP)
ROW = Similar(Hit(CLIP, "Clip", 200.0, None, None), None)
OTHER = Similar(Hit(CASED.ref, "Cased", 200.0, None, None), None)
VIDEO = replace(ROW, kind="video")
SONG = replace(ROW, kind="song")


def known(entry: Entry, *found: Similar) -> set[str]:
    queued = SAVED.put(QueueState(items=(entry,)))
    return known_songs(queued.put(AutoplayState(found=found)))


def test_a_song_is_what_the_list_or_a_similar_entry_says_is_one() -> None:
    assert known(HEAD, SONG) == {CLIP}
    assert known(replace(CASED, kind="song")) == {CASED.ref}
    assert known(replace(STREAM, kind="song", similar=False)) == set()


def test_only_a_saved_entry_of_no_known_kind_counts_as_a_song() -> None:
    assert known(BACK) == known(BACK, ROW) == {CLIP}
    assert known(BACK, VIDEO) == known(BACK, replace(ROW, kind="upload")) == set()
    assert known(HEAD) == known(STREAM) == set()
    assert known(CASED, ROW, OTHER) == {CLIP}


def test_only_the_clip_needs_an_album_lookup_or_a_retry() -> None:
    rows = (replace(OTHER, kind="video"), VIDEO)
    videos = SAVED.put(AutoplayState(found=rows, refused=(CASED.ref,)))
    asked = ask_album_tracks.next_album_lookups(videos)
    assert asked.effects == (FindAlbumTrack(ROW.hit, "video"),)
    listed = SAVED.put(AutoplayState(found=(SONG,)))
    assert ask_album_tracks.next_album_lookups(listed) == Outcome(listed)
    assert CLIP not in ask_album_tracks.wanted_lookups(listed)


def test_a_saved_clip_waits_only_for_its_album_track_and_a_song_for_none() -> None:
    answered = AutoplayState(looked_up=(VideoAlbumTrack(CLIP, None),))
    both = SAVED.put(QueueState(items=(HEAD, CASED)))
    assert unanswered(both) == {HEAD.ref, CASED.ref}
    assert unanswered(both.put(answered)) == {CASED.ref}
    back = SAVED.put(QueueState(items=(BACK, replace(CASED, kind=None))))
    listed = back.put(AutoplayState(found=(replace(OTHER, kind="song"),)))
    assert unanswered(listed) == set()


def test_the_album_track_that_a_clip_of_the_list_enters_as_waits_for_nothing() -> None:
    autoplay = AutoplayState(found=(VIDEO,))
    assert unanswered(State().put(autoplay)) == {CLIP}
    looked_up = (VideoAlbumTrack(CLIP, TRACK),)
    assert unanswered(State().put(replace(autoplay, looked_up=looked_up))) == set()
