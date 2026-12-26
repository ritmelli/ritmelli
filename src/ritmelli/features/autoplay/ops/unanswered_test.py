from ritmelli.features.autoplay.ops.swap_test import CASED, CLIP, HEAD, SAVED
from ritmelli.features.autoplay.ops.unanswered import unanswered
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.queue.state import QueueState


def test_a_saved_clip_waits_only_until_its_album_track_is_answered() -> None:
    answered = AutoplayState(looked_up=(VideoAlbumTrack(CLIP, None),))
    both = SAVED.put(QueueState(items=(HEAD, CASED)))
    assert unanswered(both) == {HEAD.ref, CASED.ref}
    assert unanswered(both.put(answered)) == {CASED.ref}
