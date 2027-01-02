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
from ritmelli.sources.effects import AlbumTrack, AlbumTrackFound, Hit, Similar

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
    third = Hit("youtube:third000001", "Other", 200.0, "Channel", None)
    again = VideoAlbumTrack(third.ref, replace(TRACK, ref="youtube:album000002"))
    found = (Similar(ASKED.hit, "video"), Similar(third, "song"))
    listed = AutoplayState(found=found, looked_up=(single, again))
    left = answered(State().put(listed), TRACK, mine, VIDEO)
    assert left == (["q1"], (SimilarAsked(),))
    deleted = track_of(State(), replace(CHOSEN, ref=f"shelf:{ALBUM[8:]}"))
    named = Similar(replace(third, title="Song", channel="Artist"), "song")
    deck = State().put(PlaybackState(deleted, "playing"))
    playing = answered(deck.put(AutoplayState(found=(named,))), TRACK, VIDEO)
    assert playing == ([], (NextChanged(), SimilarAsked()))
    mine = replace(CHOSEN, title="Artist", channel="Artist - Topic")
    copy = Similar(replace(third, title="Artist", channel="Artist - Topic"), "video")
    deck = State().put(PlaybackState(track_of(State(), mine), "playing"))
    track = replace(TRACK, title="Artist", artist="Artist")
    left = answered(deck.put(AutoplayState(found=(copy,))), track, VIDEO)
    assert left == ([], (NextChanged(), SimilarAsked()))


def test_another_song_with_the_same_title_or_the_same_words_stays() -> None:
    for title, artist, other in (
        ("Open Door - Live", "Bob", "Open Door - Live"),
        ("Summer", "Rain", "Summer Rain"),
    ):
        track = replace(TRACK, title=title, artist=artist)
        for each in (CHOSEN, OTHER):
            apart = replace(each, title=other)
            left = answered(State(), track, apart, VIDEO)
            assert left == ([each.qid, "q3"], ()), title


def test_of_two_similar_videos_the_album_track_stays_and_moved_ones_both_do() -> None:
    live = replace(OTHER, title="Artist - Song (Live)")
    asked = (NextChanged(), SimilarAsked())
    assert answered(State(), TRACK, live, VIDEO) == (["q3"], asked)
    moved = (replace(each, pinned=True) for each in (live, VIDEO))
    assert answered(State(), TRACK, *moved) == (["q2", "q3"], ())
