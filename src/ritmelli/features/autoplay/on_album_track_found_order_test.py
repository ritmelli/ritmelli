from dataclasses import replace

import pytest

from ritmelli.features.autoplay.on_album_track_failed_test import DECK, ON_DECK
from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import (
    ALBUM,
    ASKED,
    COVER,
    OTHER,
    VIDEO,
    found,
)
from ritmelli.features.autoplay.on_similar_found_test import RECORD
from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack, VideoTempo
from ritmelli.features.library.ops.rows_to_keep_test import FULL, LISTED
from ritmelli.features.library.state import AnalysisAsked, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import QueueState, SimilarOrderedAfterEnd
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrackFound, FindAlbumTrack, Hit, Similar
from ritmelli.storage.effects import SaveAlbumTracks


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
    ("autoplay", "queued"),
    [
        (AutoplayState(found=(Similar(ASKED.hit, "video"),)), [ALBUM]),
        (AutoplayState(refused=(ALBUM,)), []),
    ],
)
def test_past_the_limit_a_clip_whose_album_track_is_left_out_keeps_its_row(
    autoplay: AutoplayState, queued: list[str]
) -> None:
    known = VideoAlbumTrack(LISTED.hit.ref, found(None).track)
    old = tuple(VideoAlbumTrack(ref, None) for ref in FULL)
    start = State().put(replace(autoplay, looked_up=(known, *old)))
    done = swap_for_album_track(start, found(None))
    looked_up = (known, *old[1:], VideoAlbumTrack(VIDEO.ref, found(None).track))
    assert [each.ref for each in done.state[QueueState].items] == queued
    assert done.state[AutoplayState].looked_up == looked_up
    assert done.effects == (SaveAlbumTracks(looked_up),)


def test_the_queue_of_an_ended_deck_is_told_before_its_record_is_asked() -> None:
    autoplay = AutoplayState(found=(Similar(ASKED.hit, "video"),), settled=True)
    start = ON_DECK.put(replace(DECK, status="ended")).put(autoplay)
    events = (NextChanged(), SimilarOrderedAfterEnd(), AnalysisAsked(RECORD))
    assert swap_for_album_track(start, found(COVER)).events == events
