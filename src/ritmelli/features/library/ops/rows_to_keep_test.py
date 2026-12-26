from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.library.ops.rows_to_keep import rows_to_keep
from ritmelli.features.library.state import LibraryState, Record, VideoLoudness
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack, Hit, Similar

HEARD = Record("r1", "Heard", 200.0, "heard000001", None, None, "2000-01-01T00:00:00")
QUEUED = replace(HEARD, id="r2", youtube_id="queued00001", lufs=-9.0)
LEVELED = replace(HEARD, id="r3", youtube_id="leveled0001", lufs=-9.0)
LINK = "youtube:https://soundcloud.com/artist/track"
QUEUE = QueueState(
    items=(
        Entry("q1", "shelf:r2", "Queued"),
        Entry("q2", LINK, "Link", video="link0000001"),
    ),
    played=("youtube:album000003",),
)
DECK = PlaybackState(Track("shelf:deleted0001", "Deleted"), "playing")
LISTED = Similar(Hit("youtube:listed00001", "Listed", 200.0, None, None), "video")
OTHER = Similar(Hit("youtube:listed00002", "Other", 200.0, None, None), "video")


def _album_of(clip: str, album: str) -> VideoAlbumTrack:
    return VideoAlbumTrack(clip, AlbumTrack(album, "Song", "Artist", None, 200.0))


def _measured(*refs: str) -> tuple[VideoLoudness, ...]:
    return tuple(VideoLoudness(ref, -9.0) for ref in refs)


def test_a_row_past_the_limit_stays_only_while_its_video_is_in_use() -> None:
    looked_up = (
        _album_of(LISTED.hit.ref, "youtube:album000001"),
        VideoAlbumTrack(OTHER.hit.ref, None),
        _album_of("youtube:gone0000001", "youtube:album000002"),
        _album_of("youtube:clip0000001", "youtube:album000003"),
    )
    autoplay = AutoplayState(found=(LISTED, OTHER), looked_up=looked_up)
    library = LibraryState(shelf=(HEARD, QUEUED, LEVELED))
    state = State().put(library).put(QUEUE).put(DECK).put(autoplay)
    in_use = _measured(
        "youtube:heard000001",
        "youtube:queued00001",
        LINK,
        "youtube:link0000001",
        "youtube:deleted0001",
        LISTED.hit.ref,
        "youtube:album000001",
        "youtube:clip0000001",
    )
    left = _measured(
        "youtube:gone0000001", "youtube:album000002", "youtube:leveled0001"
    )
    *newest, new = _measured(*(f"youtube:{n:011d}" for n in range(500)))
    rows = (*in_use, *left, *newest)
    assert rows_to_keep(state, rows, new) == (*in_use, *newest, new)
