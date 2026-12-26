from ritmelli.features.autoplay.ops.swap_test import CLIP, HEAD, SAVED
from ritmelli.features.autoplay.ops.unanswered import unanswered
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack


def test_a_saved_clip_waits_only_until_its_album_track_is_answered() -> None:
    answered = AutoplayState(looked_up=(VideoAlbumTrack(CLIP, None),))
    assert unanswered(SAVED) == {HEAD.ref}
    assert unanswered(SAVED.put(answered)) == set()
