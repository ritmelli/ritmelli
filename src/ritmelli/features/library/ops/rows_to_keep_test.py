from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.library.ops.rows_to_keep import rows_to_keep
from ritmelli.features.library.state import LibraryState, Record, VideoLoudness
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack, Hit, Similar

SAVED = Record("r1", "Saved", 200.0, "saved000001", None, None, "2000-01-01T00:00:00")
LINK = "youtube:https://soundcloud.com/artist/track"
QUEUE = QueueState(
    items=(
        Entry("q1", "shelf:r1", "Saved"),
        Entry("q2", LINK, "Link", video="link0000001"),
    )
)
DECK = PlaybackState(Track("shelf:deleted0001", "Deleted"), "playing")
CLIP = Similar(Hit("youtube:clip0000001", "Clip", 200.0, None, None), "video")
OTHER = Similar(Hit("youtube:clip0000002", "Other", 200.0, None, None), "video")


def _album_of(clip: str, album: str) -> VideoAlbumTrack:
    return VideoAlbumTrack(clip, AlbumTrack(album, "Song", "Artist", None, 200.0))


def _measured(*refs: str) -> tuple[VideoLoudness, ...]:
    return tuple(VideoLoudness(ref, -9.0) for ref in refs)


def test_a_row_past_the_newest_500_stays_only_while_its_video_is_in_use() -> None:
    looked_up = (
        _album_of(CLIP.hit.ref, "youtube:album000001"),
        VideoAlbumTrack(OTHER.hit.ref, None),
        _album_of("youtube:gone0000001", "youtube:album000002"),
    )
    autoplay = AutoplayState(found=(CLIP, OTHER), looked_up=looked_up)
    state = State().put(LibraryState(shelf=(SAVED,))).put(QUEUE).put(DECK).put(autoplay)
    in_use = _measured(
        "youtube:saved000001",
        LINK,
        "youtube:link0000001",
        "youtube:deleted0001",
        CLIP.hit.ref,
        "youtube:album000001",
    )
    left = _measured("youtube:gone0000001", "youtube:album000002")
    newest = _measured(*(f"youtube:{n:011d}" for n in range(500)))
    assert rows_to_keep(state, (*left, *in_use, *newest)) == (*in_use, *newest)
