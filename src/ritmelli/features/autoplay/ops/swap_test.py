from dataclasses import replace

from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState, Record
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
    of_clip = AlbumTrackFound(FindAlbumTrack(clip.hit, "video"), album)
    listed = state.put(AutoplayState(found=(clip,)))
    known = SAVED.put(QueueState(items=(CASED, replace(back, kind="video"))))
    for start, event in ((listed, cover), (known, cover), (state, of_clip)):
        assert swap(start, event)[QueueState].items == (CASED, swapped)
    for found in ((replace(clip, kind="song"),), ()):
        song = state.put(AutoplayState(found=found))
        assert swap(song, cover) == song
