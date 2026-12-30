from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.library.ops.lufs_of_test import LINK
from ritmelli.features.library.ops.rows_to_keep import rows_to_keep
from ritmelli.features.library.state import LibraryState, Record, VideoLoudness
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack, Hit, Similar

FULL = tuple(f"youtube:{n:011d}" for n in range(500))
QUEUED = Record("r2", "Queued", 200.0, "queued00001", None, None, "2000-01-01T00:00:00")
QUEUE = QueueState(
    items=(
        Entry("q1", "shelf:r2", "Queued"),
        Entry("q2", LINK, "Link", video="link0000001"),
    ),
    played=("youtube:album000003",),
)
DECK = PlaybackState(Track("shelf:deleted0001", "Deleted"), "playing")
LISTED = Similar(Hit("youtube:listed00001", "Listed", 200.0, None, None), "video")


def _album_of(clip: str, album: str, title: str = "Song") -> VideoAlbumTrack:
    return VideoAlbumTrack(clip, AlbumTrack(album, title, "Artist", None, 200.0))


def _measured(*refs: str) -> tuple[VideoLoudness, ...]:
    return tuple(VideoLoudness(ref, -9.0) for ref in refs)


def test_a_row_past_the_limit_stays_only_while_its_video_is_in_use() -> None:
    looked_up = (
        _album_of(LISTED.hit.ref, "youtube:album000001"),
        VideoAlbumTrack("youtube:none0000001", None),
        _album_of("youtube:gone0000001", "youtube:album000002"),
        _album_of("youtube:clip0000001", "youtube:album000003"),
        _album_of("youtube:clip0000002", "youtube:album000004", "Removed"),
    )
    autoplay = AutoplayState(
        left_out_songs=("artist removed",), found=(LISTED,), looked_up=looked_up
    )
    library = LibraryState(shelf=(QUEUED,))
    state = State().put(library).put(QUEUE).put(DECK).put(autoplay)
    in_use = _measured(
        "youtube:queued00001",
        LINK,
        "youtube:link0000001",
        "youtube:deleted0001",
        LISTED.hit.ref,
        "youtube:album000001",
        "youtube:clip0000001",
        "youtube:clip0000002",
    )
    left = _measured(*(each.ref for each in looked_up[1:3]), "youtube:album000002")
    *newest, new = _measured(*FULL)
    rows = (*in_use, *left, *newest)
    assert rows_to_keep(state, rows, new) == (*in_use, *newest, new)


def test_the_clips_of_the_album_track_of_one_played_or_taken_out_stay_known() -> None:
    clip, album = "youtube:Clip0000003", "youtube:album000005"
    kept = (_album_of(clip, album), _album_of("youtube:clip0000004", album))
    gone = [_album_of(f"youtube:{each}0000003", LINK) for each in ("clip", "Clyp")]
    *past, new = (VideoAlbumTrack(ref, None) for ref in FULL)
    known = AutoplayState(looked_up=(*kept, *gone, *past, new))
    played = State().put(known).put(QueueState(played=(clip,)))
    for state in (played, State().put(replace(known, refused=(clip,)))):
        rows = rows_to_keep(state, (*kept, *gone, *past), new)
        assert rows == (*kept, *past, new)
