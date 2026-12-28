from dataclasses import replace

from ritmelli.features.autoplay.on_similar_found import similar_found
from ritmelli.features.autoplay.on_similar_found_test import ASKED
from ritmelli.features.autoplay.ops.known_songs import known_songs
from ritmelli.features.autoplay.ops.next_hour import left_to_add, next_hour, places
from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.autoplay.ops.swap_test import CASED, CLIP, HEAD, SAVED, TRACK
from ritmelli.features.autoplay.ops.unanswered import unanswered
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import FindAlbumTrack, Hit, Similar, SimilarFound

MIX = Similar(Hit(CLIP, "Clip", 200.0, None, None), None)
VIDEO = replace(MIX, kind="video")
SONG = replace(MIX, kind="song")
LOOKED = (VideoAlbumTrack(CLIP, TRACK),)


def test_only_recommendations_keep_their_song_kind_after_the_list_leaves() -> None:
    song = replace(CASED, kind="song")
    chosen = replace(HEAD, similar=False)
    assert known_songs(SAVED.put(QueueState((song, chosen)))) == {CASED.ref}


def test_a_saved_clip_uses_its_video_for_lookup_and_queue_order() -> None:
    rows = (Similar(replace(MIX.hit, ref=CASED.ref), "upload"), VIDEO)
    listed = SAVED.put(AutoplayState(found=rows, refused=(CASED.ref,)))
    asked = similar_found(listed, SimilarFound(ASKED, ()))
    assert asked.state[AutoplayState].found == (VIDEO,)
    assert asked.effects == (FindAlbumTrack(MIX.hit, "video"),)
    queue = (HEAD, CASED)
    ordered = SAVED.put(QueueState(queue)).put(AutoplayState(found=rows))
    assert next_hour(ordered, queue, len(queue)) == [CASED, HEAD]
    assert unanswered(ordered) == {HEAD.ref, CASED.ref}
    answered = AutoplayState(found=rows, looked_up=LOOKED)
    assert unanswered(ordered.put(answered)) == {CASED.ref}
    album, other = swap(ordered, CLIP, TRACK)[QueueState].items
    assert (album.ref, album.video, other) == (TRACK.ref, None, CASED)
    waiting = SAVED.put(QueueState((album,))).put(AutoplayState(found=(MIX,)))
    assert swap(waiting, CLIP, TRACK) == waiting
    for found in ((), (SONG,), (MIX,)):
        back = SAVED.put(AutoplayState(found=found))
        assert not unanswered(back) and swap(back, CLIP, TRACK) == back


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
