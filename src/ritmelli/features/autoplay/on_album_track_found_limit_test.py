from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import (
    AlbumTrack,
    AlbumTrackFound,
    FindAlbumTrack,
    Hit,
    Similar,
)
from ritmelli.storage.effects import SaveAlbumTracks

OLD = tuple(VideoAlbumTrack(f"youtube:{n:011d}", None) for n in range(500))
ASKED = FindAlbumTrack(Hit("youtube:asked000001", "Asked", 200.0, None, None), "video")
NEW = VideoAlbumTrack(ASKED.hit.ref, None)
CLIP = Similar(Hit("youtube:clip0000001", "Clip", 200.0, None, None), "video")
ALBUM = AlbumTrack("youtube:album000001", "Song", "Artist", None, 200.0)
QUEUED = Entry("q1", ALBUM.ref, ALBUM.title, 200.0, similar=True, kind="song")


def test_the_oldest_album_track_past_500_leaves_the_state_and_the_disk() -> None:
    start = State().put(QueueState()).put(AutoplayState(looked_up=OLD))
    looked_up = (*OLD[1:], NEW)
    after = start.put(AutoplayState(looked_up=looked_up))
    assert swap_for_album_track(start, AlbumTrackFound(ASKED, None)) == Outcome(
        after, effects=(SaveAlbumTracks(looked_up),)
    )


def test_a_clip_of_the_list_whose_album_track_is_queued_is_not_added_again() -> None:
    known = VideoAlbumTrack(CLIP.hit.ref, ALBUM)
    autoplay = AutoplayState(found=(CLIP,), looked_up=(known, *OLD))
    start = State().put(QueueState(items=(QUEUED,), next_qid=2)).put(autoplay)
    done = swap_for_album_track(start, AlbumTrackFound(ASKED, None))
    assert done.state[QueueState] == start[QueueState]
    assert done.effects == (SaveAlbumTracks((known, *OLD[1:], NEW)),)
