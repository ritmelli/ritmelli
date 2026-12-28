from dataclasses import replace

from ritmelli.features.autoplay.ops import ask_album_tracks
from ritmelli.features.autoplay.ops.known_songs import known_songs
from ritmelli.features.autoplay.ops.next_hour import left_to_add, next_hour, places
from ritmelli.features.autoplay.ops.swap_test import CASED, CLIP, HEAD, SAVED, TRACK
from ritmelli.features.autoplay.ops.unanswered import unanswered
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import FindAlbumTrack, Hit, Similar

BACK = replace(HEAD, kind=None)
MIX = Similar(Hit(CLIP, "Clip", 200.0, None, None), None)
OTHER = Similar(replace(MIX.hit, ref=CASED.ref), None)
VIDEO = replace(MIX, kind="video")
SONG = replace(MIX, kind="song")
LOOKED = (VideoAlbumTrack(CLIP, TRACK),)


def test_only_a_saved_entry_of_no_known_kind_counts_as_a_song() -> None:
    def known(entry: Entry, *found: Similar) -> set[str]:
        queued = SAVED.put(QueueState(items=(entry,)))
        return known_songs(queued.put(AutoplayState(found=found)))

    assert known(HEAD, SONG) == known(BACK) == known(BACK, MIX) == {CLIP}
    assert known(replace(CASED, kind="song")) == {CASED.ref}
    assert known(replace(CASED, kind="song", similar=False)) == set()
    assert known(BACK, VIDEO) == known(BACK, replace(MIX, kind="upload")) == set()
    assert known(HEAD) == known(replace(BACK, ref=CLIP)) == set()
    assert known(CASED, MIX, OTHER) == {CLIP}


def test_a_saved_clip_uses_its_video_for_lookup_and_queue_order() -> None:
    rows = (replace(OTHER, kind="video"), VIDEO)
    listed = SAVED.put(AutoplayState(found=rows, refused=(CASED.ref,)))
    asked = ask_album_tracks.next_album_lookups(listed)
    assert asked.effects == (FindAlbumTrack(MIX.hit, "video"),)
    song = SAVED.put(AutoplayState(found=(SONG,)))
    assert CLIP not in ask_album_tracks.wanted_lookups(song)
    queue = (HEAD, CASED)
    both = SAVED.put(QueueState(queue))
    ordered = both.put(AutoplayState(found=rows))
    assert next_hour(ordered, queue, 5) == [CASED, HEAD]
    assert unanswered(both) == {HEAD.ref, CASED.ref}
    assert unanswered(both.put(AutoplayState(looked_up=LOOKED))) == {CASED.ref}
    back = SAVED.put(QueueState(items=(BACK, replace(CASED, kind=None))))
    listed = AutoplayState(found=(replace(OTHER, kind="song"),))
    assert not unanswered(back.put(listed))


def test_only_an_unsaved_mix_clip_enters_as_its_album_track() -> None:
    album = Similar(replace(MIX.hit, ref=TRACK.ref), "song")
    saved = SAVED.put(QueueState())
    for row in (MIX, SONG):
        listed = AutoplayState(found=(row, album), looked_up=LOOKED)
        start = State().put(listed)
        assert places(start) == {CLIP: 0, TRACK.ref: 0}
        assert not left_to_add(start.put(QueueState(played=(TRACK.ref,))))
        expected = TRACK.ref if row is MIX else CLIP
        assert [e.ref for e in left_to_add(start)] == [expected]
        assert [e.ref for e in left_to_add(saved.put(listed))] == [CLIP]
    video = AutoplayState(found=(VIDEO,))
    assert unanswered(State().put(video)) == {CLIP}
    assert not unanswered(State().put(replace(video, looked_up=LOOKED)))
    loop = (*LOOKED, VideoAlbumTrack(TRACK.ref, replace(TRACK, ref=CLIP)))
    assert not unanswered(State().put(replace(video, looked_up=loop)))
