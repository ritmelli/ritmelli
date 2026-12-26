from dataclasses import replace

import pytest

from ritmelli.features.autoplay.ops.swap import swap
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.queue.ops.renamed import renamed
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack

BARE = Record("", "", None, None, None, None, "2000-01-01T00:00:00")
OF_CLIP = replace(BARE, id="r1", youtube_id="clip0000001")
OF_ALBUM = replace(BARE, id="r2", youtube_id="album000001")
MINE = replace(OF_CLIP, title="Mine", album_title="Mine", album_artist="Singer")
OWN = replace(OF_ALBUM, title="Own", album_title="Own, live", album_artist="Band")
REF = "youtube:clip0000001"
FOUND = Entry("q1", REF, "Clip", 275.0, "ArtistVEVO", "clip.jpg", similar=True)
CLIP = replace(FOUND, video="clip0000001")
OTHER = Entry("q2", "youtube:clip0000002", "Two", similar=True, album_title="Two, live")
TRACK = AlbumTrack("youtube:album000001", "Song", "Artist", "album.jpg", 238.0)


def named(state: State, /) -> list[tuple[str, str | None, str | None]]:
    items = state[QueueState].items
    return [(each.title, each.album_title, each.album_artist) for each in items]


def test_the_album_track_keeps_the_place_of_the_clip_and_nothing_of_its_song() -> None:
    clip = replace(CLIP, pinned=True, seed_title="Seed", kind="video")
    start = State().put(QueueState(items=(OTHER, clip)))
    mine = renamed(start.put(LibraryState(shelf=(MINE,))), MINE)
    assert named(mine) == [("Two", "Two, live", None), ("Mine", "Mine", "Singer")]
    track = replace(TRACK, ref="mock:album")
    album = Entry("q1", "mock:album", "Song", 238.0, "Artist", "album.jpg")
    placed = replace(album, similar=True, pinned=True, seed_title="Seed", kind="song")
    after = mine.put(replace(mine[QueueState], items=(OTHER, placed)))
    assert swap(mine, REF, track) == after
    assert swap(mine, REF, None) == mine


def test_an_album_track_on_the_shelf_takes_a_new_name_of_its_own_record_only() -> None:
    start = State().put(LibraryState(shelf=(MINE, OWN)))
    swapped = swap(start.put(QueueState(items=(CLIP,))), REF, TRACK)
    clip_renamed = renamed(swapped, MINE)
    own_renamed = renamed(clip_renamed, OWN)
    source, own = ("Song", None, None), ("Own", "Own, live", "Band")
    states = (swapped, clip_renamed, own_renamed)
    assert [named(each) for each in states] == [[source], [source], [own]]


@pytest.mark.parametrize("clip", [FOUND, CLIP])
def test_a_clip_renamed_before_the_swap_leaves_no_name_to_the_album_track(
    clip: Entry,
) -> None:
    start = State().put(LibraryState(shelf=(MINE, OWN)))
    mine = renamed(start.put(QueueState(items=(clip,))), MINE)
    assert named(swap(mine, REF, TRACK)) == [("Song", None, None)]
