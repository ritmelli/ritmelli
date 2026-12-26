from dataclasses import replace

import pytest

from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import (
    ALBUM,
    ASKED,
    COVER,
    OTHER,
    VIDEO,
    found,
)
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack, VideoTempo
from ritmelli.features.library.ops.rows_to_keep_test import LISTED
from ritmelli.features.library.ops.tuning import NEWEST_ROWS
from ritmelli.features.library.state import Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import AlbumTrackFound, FindAlbumTrack, Hit, Similar
from ritmelli.storage.effects import SaveAlbumTracks

QUEUED = Entry("q1", ALBUM, "Song", 238.0, "Artist", similar=True, kind="song")


def test_the_album_track_with_no_tempo_yet_goes_after_the_one_in_reach() -> None:
    deck = PlaybackState(Track("youtube:deck0000001", "Deck"), "playing")
    tempos = (
        VideoTempo("youtube:deck0000001", Tempo(118.0, 120.0)),
        VideoTempo(OTHER.ref, Tempo(122.0, 122.0)),
    )
    start = State().put(deck).put(AutoplayState(analyzed=tempos))
    start = start.put(QueueState(items=(VIDEO, OTHER)))
    after = swap_for_album_track(start, found(COVER)).state[QueueState].items
    assert [(each.qid, each.ref) for each in after] == [
        ("q2", OTHER.ref),
        ("q3", ALBUM),
    ]


def test_the_album_track_found_frees_its_place_and_picks_the_next_in_the_hour() -> None:
    clips = tuple(
        Similar(Hit(f"youtube:clip000000{n}", "Clip", 200.0, None, None), "video")
        for n in range(2, 8)
    )
    out = (VIDEO.ref, *(each.hit.ref for each in clips[:4]))
    start = State().put(QueueState(items=(VIDEO, OTHER), next_qid=4))
    state = start.put(AutoplayState(found=clips, looking_up=out))
    done = swap_for_album_track(state, found(COVER))
    assert done.effects[1:] == (FindAlbumTrack(clips[4].hit, "video"),)
    assert done.state[AutoplayState].looking_up == (*out[1:], clips[4].hit.ref)


def test_a_second_answer_for_a_video_replaces_its_row() -> None:
    first = swap_for_album_track(State(), found(COVER)).state
    done = swap_for_album_track(first, AlbumTrackFound(ASKED, None)).state
    rows = (VideoAlbumTrack(VIDEO.ref, None),)
    assert done[AutoplayState].looked_up == rows


@pytest.mark.parametrize(
    ("queue", "autoplay"),
    [
        (QueueState(items=(QUEUED,), next_qid=2), AutoplayState(found=(LISTED,))),
        (QueueState(), AutoplayState(refused=(ALBUM,))),
        (QueueState(played=(ALBUM,)), AutoplayState()),
    ],
)
def test_past_the_limit_a_clip_whose_album_track_is_left_out_keeps_its_row(
    queue: QueueState, autoplay: AutoplayState
) -> None:
    known = VideoAlbumTrack(LISTED.hit.ref, found(None).track)
    refs = (f"youtube:{n:011d}" for n in range(int(NEWEST_ROWS)))
    old = tuple(VideoAlbumTrack(ref, None) for ref in refs)
    start = State().put(queue).put(replace(autoplay, looked_up=(known, *old)))
    looked_up = (known, *old[1:], VideoAlbumTrack(VIDEO.ref, None))
    assert swap_for_album_track(start, AlbumTrackFound(ASKED, None)) == Outcome(
        start.put(replace(autoplay, looked_up=looked_up)),
        effects=(SaveAlbumTracks(looked_up),),
    )
