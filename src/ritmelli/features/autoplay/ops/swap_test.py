from dataclasses import replace

import pytest

from ritmelli.features.autoplay.on_album_track_found import swap_for_album_track
from ritmelli.features.autoplay.on_album_track_found_test import OTHER, TEMPO, VIDEO
from ritmelli.features.autoplay.ops.swap import swap, swapped
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.renamed import renamed
from ritmelli.features.queue.ops.renamed_test import EDITED
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import (
    AlbumTrack,
    AlbumTrackFound,
    FindAlbumTrack,
    Hit,
    Similar,
)

CLIP = "youtube:Clip0000001"
RECORD = Record("Clip0000001", "Clip", 200.0, "Clip0000001", None, None, "2026-01-01")
HEAD = Entry("q1", "shelf:Clip0000001", "Clip", 200.0, similar=True, kind="video")
CASED = Entry("q9", "youtube:clip0000001", "Cased", 200.0, similar=True, kind="video")
QUEUED = State().put(QueueState(items=(HEAD,)))
SAVED = QUEUED.put(LibraryState(shelf=(RECORD,)))
TRACK = AlbumTrack("youtube:Album", " a SONG ", " the BAND ", " Cover.jpg ", 238.6)
BARE = replace(TRACK, artist=None, duration=None)
MEASURED = AutoplayState(analyzed=(VideoTempo(TRACK.ref, Tempo(98.0, None)),))
OF_CLIP = replace(EDITED, youtube_id="Clip0000001", tempo=TEMPO)
RENAMED = replace(OF_CLIP, album_title=OF_CLIP.title)
OWN = replace(EDITED, id="r2", title="Own", youtube_id="Album")
FOUND = replace(VIDEO, ref="youtube:Clip0000001", thumb=" Clip.jpg ")
CAME_BACK = replace(FOUND, kind=None, video="Clip0000001")
PINNED = replace(CAME_BACK, kind="video", pinned=True, seed_title="Seed")
NAMED = replace(OTHER, album_title="Two, live", album_artist="Duo", video="Clip0000001")
NEAR = (
    replace(NAMED, ref="youtube:CLIP0000001"),
    replace(NAMED, ref="youtube:Clip0000002"),
    replace(NAMED, ref=FOUND.ref, similar=False),
)
PAST = QueueState(
    history=(Track("mock:past", "Past"),), played=("youtube:ALBUM", "youtube:Album2")
)


def test_its_album_track_takes_the_place_of_a_saved_clip_but_not_of_a_song() -> None:
    back = replace(HEAD, kind=None, video="Clip0000001", album_title="Mine")
    back = replace(back, album_artist="Me")
    state = SAVED.put(QueueState(items=(CASED, back)))
    album = AlbumTrack("youtube:album000001", "Album", "Artist", None, 238.0)
    swapped = Entry(
        "q1", album.ref, "Album", 238.0, "Artist", similar=True, kind="song"
    )
    clip = Similar(Hit(CLIP, "Clip", 200.0, None, None), "video")
    cover = AlbumTrackFound(FindAlbumTrack(clip.hit, None, tag="cover"), album)
    listed = state.put(AutoplayState(found=(clip,)))
    known = SAVED.put(QueueState(items=(CASED, replace(back, kind="video"))))
    for start, tag in ((listed, "cover"), (known, "cover"), (state, "")):
        assert swap(start, CLIP, album, tag)[QueueState].items == (CASED, swapped)
    for found in ((replace(clip, kind="song"),), ()):
        song = state.put(AutoplayState(found=found))
        after = swap_for_album_track(song, cover).state
        assert after[QueueState].items == (CASED, back)


@pytest.mark.parametrize(
    ("clip", "shelf", "track", "thumb"),
    [
        (FOUND, (RENAMED,), TRACK, " Cover.jpg "),
        (CAME_BACK, (OF_CLIP, OWN), BARE, " Cover.jpg "),
        (PINNED, (RENAMED, OWN), replace(TRACK, cover=None), " Clip.jpg "),
    ],
)
def test_the_album_track_takes_the_place_of_the_clip_and_no_name_of_its_record(
    clip: Entry, shelf: tuple[Record, ...], track: AlbumTrack, thumb: str
) -> None:
    queue = replace(PAST, items=(*NEAR, clip, replace(clip, qid="q9")))
    held = State().put(LibraryState(shelf=shelf)).put(MEASURED).put(queue)
    start = renamed(held, shelf[0])
    *near, named, again = start[QueueState].items
    placed = replace(
        clip,
        ref="youtube:Album",
        title=" a SONG ",
        duration=track.duration,
        channel=track.artist,
        thumb=thumb,
        kind="song",
        tempo=Tempo(98.0, None),
        video=None,
    )
    after = start.put(replace(PAST, items=(*near, placed, again)))
    assert swap(start, clip.ref, track) == after
    assert swap(after, NEAR[1].ref, track) == after
    assert swap(start, clip.ref, None) == start
    assert swapped(start, named, None) == named


def test_the_fifth_similar_song_after_twenty_chosen_becomes_its_album_track() -> None:
    clip = replace(FOUND, seed_title="Seed", album_title="Mine", album_artist="Singer")
    before = tuple(
        replace(OTHER, qid=f"o{n}", ref=f"youtube:before{n:05}", similar=n >= 20)
        for n in range(24)
    )
    album = Entry("q3", "youtube:Album", " a SONG ", 238.6, " the BAND ", " Cover.jpg ")
    placed = replace(album, similar=True, seed_title="Seed", kind="song")
    start, after = (State().put(QueueState(items=(*before, e))) for e in (clip, placed))
    assert swap(start, clip.ref, TRACK) == after
