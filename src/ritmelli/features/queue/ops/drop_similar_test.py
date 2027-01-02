from dataclasses import replace
from itertools import permutations

from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import Track
from ritmelli.features.queue.ops.drop_similar import (
    drop_same_song,
    drop_similar,
    drop_unpinned,
)
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack

MINE = Entry("q1", "mock:one", "One")
LATER = Entry("q2", "mock:two", "Two")
SIMILAR = Entry("q3", "mock:three", "Three", similar=True)
PINNED = Entry("q4", "mock:four", "Four", similar=True, pinned=True)
RADIO = Entry(
    "q8",
    "youtube:hhhhhhhhhhh",
    "Eight",
    200.0,
    "Artist",
    "mock:cover",
    similar=True,
    kind="song",
    pinned=True,
    tempo=Tempo(120.0, 121.0),
    seed_title="Before",
)
CLIP = replace(RADIO, qid="q11", kind="video")
EDITED = replace(RADIO, qid="q12", kind="upload", album_title="A", album_artist="B")
BACK = replace(RADIO, qid="q9", kind=None, video="hhhhhhhhhhh", from_youtube=True)
MOVED = (RADIO, CLIP, EDITED, BACK)
LOOSE = tuple(replace(each, qid=f"{each.qid}0", pinned=False) for each in MOVED)
QIDS = [each.qid for each in MOVED]


def test_every_similar_entry_leaves_the_queue_and_the_built_order() -> None:
    thirty, tenth = replace(MINE, qid="q30"), replace(SIMILAR, qid="q10")
    items = (LATER, SIMILAR, MINE, PINNED, thirty, tenth, *MOVED, *LOOSE)
    loose = [each.qid for each in LOOSE]
    order = ("q30", "q3", "q10", *loose, "q1", *QIDS[::-1], "q4", "q2")
    queue = QueueState(items=items, shuffle=True, built_order=order)
    order = ("q30", "q1", "q2")
    left = QueueState(items=(LATER, MINE, thirty), shuffle=True, built_order=order)
    assert drop_similar(State().put(queue)) == State().put(left)


def test_a_moved_similar_entry_stays_put_unless_it_is_the_video_that_plays() -> None:
    same = Entry("q5", "shelf:r1", "Same", similar=True, pinned=True)
    record = Record("r1", "Same", None, "aaaaaaaaaaa", None, None, "")
    shelf = State().put(LibraryState(shelf=(record,)))
    again = Entry("q6", "youtube:aaaaaaaaaaa", "Again")
    near = replace(PINNED, qid="q7", ref="youtube:aaaaaaaaaaA")
    loose = [each.qid for each in LOOSE]
    order = ("q3", "q1", *loose, "q4", *QIDS[::-1], "q5", "q2", "q6", "q7")
    items = (RADIO, PINNED, LATER, same, MINE, SIMILAR, again, near, *LOOSE, *MOVED[1:])
    queue = QueueState(items=items, shuffle=True, built_order=order)
    radio, *moved = [replace(each, seed_title=None) for each in MOVED]
    kept = (radio, PINNED, LATER, MINE, again, near, *moved)
    built = ("q1", "q4", *QIDS[::-1], "q2", "q6", "q7")
    left = QueueState(items=kept, shuffle=True, built_order=built)
    dropped = drop_unpinned(shelf.put(queue), "youtube:aaaaaaaaaaa")
    assert dropped == shelf.put(left)


def test_a_moved_similar_entry_leaves_as_a_video_of_its_album_track_plays() -> None:
    clip, album = "youtube:-bCdEfGhIjk", "youtube:dDdDd-1234d"
    other, near = "youtube:-bCdEfGhIjK", "youtube:dDdDd-1234D"
    lyrics = "youtube:eeeeeeeeee_"
    track = AlbumTrack(album, "Four", None, None, None)
    rows = (
        VideoAlbumTrack("youtube:ggggggggggg", None),
        VideoAlbumTrack(clip, track),
        VideoAlbumTrack(other, replace(track, ref=near)),
        VideoAlbumTrack(lyrics, track),
    )
    start = State().put(AutoplayState(on=False, looked_up=rows))
    alone = replace(PINNED, qid="q6", ref="youtube:ggggggggggg")
    stay = (MINE, replace(PINNED, qid="q5", ref=other), alone)
    named = [replace(each, seed_title="Before") for each in stay[1:]]
    for held, playing in permutations((clip, album, lyrics), 2):
        back = replace(BACK, video=held.removeprefix("youtube:"))
        moved = [replace(each, ref=held) for each in (PINNED, *MOVED[:3], back)]
        for leaving in (moved, ()):
            queue = QueueState(items=(MINE, *leaving, *named))
            dropped = drop_unpinned(start.put(queue), playing)
            assert dropped[QueueState].items == stay


def test_the_song_that_plays_leaves_only_in_the_similar_entries_nobody_moved() -> None:
    clip = Entry("q5", "youtube:bbbbbbbbbbb", "Song Title (Clip)", similar=True)
    moved, mine = replace(clip, qid="q6", pinned=True), replace(MINE, title=clip.title)
    order = ("q5", "q1", "q3", "q6")
    queue = QueueState((mine, SIMILAR, clip, moved), shuffle=True, built_order=order)
    left = replace(queue, items=(mine, SIMILAR, moved), built_order=("q1", "q3", "q6"))
    playing = Track("youtube:aaaaaaaaaaa", "Song Title")
    assert drop_same_song(State().put(queue), playing) == State().put(left)
