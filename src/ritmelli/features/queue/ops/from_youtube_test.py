from dataclasses import replace

from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.entry_of import entry_of
from ritmelli.features.queue.ops.from_youtube import from_youtube, pasted_from_youtube
from ritmelli.features.queue.ops.renamed import renamed
from ritmelli.features.queue.ops.renamed_test import EDITED, START, VIDEO
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import QueueState

ID = "private-keY"


def test_only_a_song_asked_by_the_id_of_its_video_is_sure() -> None:
    asked = {
        f"youtube:{ID}": True,
        f"youtube:{ID}s": False,
        f"youtube:https://www.youtube.com/watch?v={ID}": False,
        f"shelf:{ID}": False,
    }
    assert {each: from_youtube(each) for each in asked} == asked


def test_a_pasted_link_is_sure_when_it_names_the_video_and_an_id_alone_is_not() -> None:
    consent = "https://consent.youtube.com/m?continue=http%3A%2F%2F127.0.0.1%2F"
    given = {
        f"https://youtu.be/{ID}": True,
        f"https://www.youtube.com/watch?v={ID}": True,
        f"{consent}{ID}.mp3": False,
        f"https://127.0.0.1/youtu.be/{ID}.mp3": False,
        ID: False,
    }
    assert {each: pasted_from_youtube(each) for each in given} == given


def test_a_song_named_by_a_record_in_doubt_loses_its_id_and_the_queue_keeps_it_so() -> (
    None
):
    song = Track(f"youtube:{VIDEO}", "One", video=VIDEO, from_youtube=True)
    for sure, video in ((True, VIDEO), (False, None)):
        start = START.put(PlaybackState(song)).put(QueueState((entry_of(song),)))
        left = renamed(start, replace(EDITED, from_youtube=sure))
        told = replace(song, title="Uno", video=video, from_youtube=sure)
        assert left[PlaybackState].track == told
        assert track_of(left, left[QueueState].items[0]) == told
