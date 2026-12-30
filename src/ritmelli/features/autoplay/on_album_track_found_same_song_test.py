from dataclasses import replace

import pytest

from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import (
    ALBUM,
    ASKED,
    CHOSEN,
    CLIP,
    OTHER,
    VIDEO,
)
from ritmelli.features.autoplay.state import (
    AutoplayState,
    SimilarAsked,
    VideoAlbumTrack,
)
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.ops.track_of import track_of
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Event, State
from ritmelli.sources.effects import AlbumTrack, AlbumTrackFound, Similar

TRACK = AlbumTrack(ALBUM, "Song", "Artist, Guest", None, 238.0)
RECORD = Record("r1", "Mine", None, ALBUM[8:], None, None, "")
SHELF = State().put(LibraryState(shelf=(RECORD,)))


def answered(
    start: State, track: AlbumTrack, *items: Entry
) -> tuple[list[str], tuple[Event, ...]]:
    found = AlbumTrackFound(ASKED, track)
    done = swap_for_album_track(start.put(QueueState(items)), found)
    return [each.qid for each in done.state[QueueState].items], done.events


@pytest.mark.parametrize(
    ("track", "chosen"),
    [
        (
            TRACK,
            (
                replace(CHOSEN, title="Artist - Song (feat. Guest)"),
                replace(CHOSEN, title="Song", channel="Guest - Topic"),
            ),
        ),
        (
            replace(TRACK, artist=None),
            (
                replace(CHOSEN, ref="shelf:r1"),
                replace(CHOSEN, ref=f"shelf:{ALBUM[8:]}"),
                replace(CHOSEN, ref="youtube:https://youtu.be/a", video=ALBUM[8:]),
                replace(CHOSEN, ref=CLIP),
            ),
        ),
    ],
)
def test_a_similar_video_of_a_song_a_person_chose_leaves_and_asks_for_another(
    track: AlbumTrack, chosen: tuple[Entry, ...]
) -> None:
    for mine in chosen:
        deck = SHELF.put(PlaybackState(track_of(SHELF, mine), "playing"))
        playing = answered(deck, track, VIDEO, OTHER)
        assert playing == (["q2"], (NextChanged(), SimilarAsked())), mine.ref
        queued = answered(SHELF, track, mine, OTHER, VIDEO)
        assert queued == (["q1", "q2"], (SimilarAsked(),)), mine.ref


def test_the_video_that_left_does_not_come_back_as_its_album_track() -> None:
    mine = replace(CHOSEN, title="Song", channel="Artist Records")
    single = VideoAlbumTrack(mine.ref, replace(TRACK, ref="youtube:single00001"))
    listed = AutoplayState(found=(Similar(ASKED.hit, "video"),), looked_up=(single,))
    left = answered(State().put(listed), TRACK, mine, VIDEO)
    assert left == (["q1"], (SimilarAsked(),))


@pytest.mark.parametrize(
    ("title", "artist", "other"),
    [("Open Door", "Bob", "Open Door"), ("Summer", "Rain", "Summer Rain")],
)
def test_another_song_stays_and_of_two_similar_videos_of_one_song_one_leaves(
    title: str, artist: str, other: str
) -> None:
    track = replace(TRACK, title=title, artist=artist)
    mine, similar = (replace(each, title=other) for each in (CHOSEN, OTHER))
    live = replace(OTHER, title=f"{artist} - {title} (Live)")
    for apart in (mine, similar):
        assert answered(State(), track, apart, VIDEO) == ([apart.qid, "q3"], ())
    asked = (NextChanged(), SimilarAsked())
    assert answered(State(), track, live, VIDEO) == (["q3"], asked)
