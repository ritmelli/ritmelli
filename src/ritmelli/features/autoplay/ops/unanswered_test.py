from dataclasses import replace

from ritmelli.features.autoplay.ops.swap_test import CASED, CLIP, HEAD, SAVED
from ritmelli.features.autoplay.ops.unanswered import unanswered
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.queue.state import QueueState
from ritmelli.sources.effects import Hit, Similar


def test_a_saved_clip_waits_only_for_its_album_track_and_a_song_for_none() -> None:
    answered = AutoplayState(looked_up=(VideoAlbumTrack(CLIP, None),))
    both = SAVED.put(QueueState(items=(HEAD, CASED)))
    assert unanswered(both) == {HEAD.ref, CASED.ref}
    assert unanswered(both.put(answered)) == {CASED.ref}
    back = tuple(replace(each, kind=None) for each in (HEAD, CASED))
    row = Similar(Hit(CASED.ref, "Cased", 200.0, None, None), "song")
    songs = SAVED.put(QueueState(items=back)).put(AutoplayState(found=(row,)))
    assert unanswered(songs) == set()
