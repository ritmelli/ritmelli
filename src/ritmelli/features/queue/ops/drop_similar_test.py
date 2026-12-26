from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.queue.ops.drop_similar import drop_similar, drop_unpinned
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
BACK = replace(RADIO, qid="q9", kind=None, video="hhhhhhhhhhh", from_youtube=True)


def test_every_similar_entry_leaves_the_queue_and_the_built_order() -> None:
    thirty, tenth = replace(MINE, qid="q30"), replace(SIMILAR, qid="q10")
    queue = QueueState(
        items=(LATER, SIMILAR, MINE, PINNED, thirty, tenth, RADIO, BACK),
        shuffle=True,
        built_order=("q30", "q3", "q10", "q1", "q9", "q4", "q8", "q2"),
    )
    order = ("q30", "q1", "q2")
    left = QueueState(items=(LATER, MINE, thirty), shuffle=True, built_order=order)
    assert drop_similar(State().put(queue)) == State().put(left)


def test_a_moved_similar_entry_stays_put_unless_it_is_the_video_that_plays() -> None:
    same = Entry("q5", "shelf:r1", "Same", similar=True, pinned=True)
    record = Record("r1", "Same", None, "aaaaaaaaaaa", None, None, "")
    shelf = State().put(LibraryState(shelf=(record,)))
    again = Entry("q6", "youtube:aaaaaaaaaaa", "Again")
    near = replace(PINNED, qid="q7", ref="youtube:aaaaaaaaaaA")
    loose = [replace(each, qid=f"{each.qid}0", pinned=False) for each in (RADIO, BACK)]
    order = ("q3", "q1", "q80", "q4", "q9", "q5", "q2", "q90", "q6", "q7", "q8")
    items = (PINNED, LATER, same, MINE, SIMILAR, again, near, *loose, RADIO, BACK)
    queue = QueueState(items=items, shuffle=True, built_order=order)
    moved = [replace(each, seed_title=None) for each in (RADIO, BACK)]
    kept = (PINNED, LATER, MINE, again, near, *moved)
    built = ("q1", "q4", "q9", "q2", "q6", "q7", "q8")
    left = QueueState(items=kept, shuffle=True, built_order=built)
    dropped = drop_unpinned(shelf.put(queue), "youtube:aaaaaaaaaaa")
    assert dropped == shelf.put(left)


def test_a_moved_similar_entry_stops_naming_the_track_of_the_list_before() -> None:
    second = replace(PINNED, qid="q5")
    named = [replace(each, seed_title="Before") for each in (PINNED, second)]
    for queue, kept in (
        ((named[0], MINE, named[1]), (PINNED, MINE, second)),
        ((MINE, *named), (MINE, PINNED, second)),
    ):
        start = State().put(QueueState(items=queue))
        dropped = drop_unpinned(start, "youtube:aaaaaaaaaaa")
        assert dropped[QueueState].items == kept


def test_a_moved_similar_entry_leaves_as_a_video_of_the_same_album_track_plays() -> (
    None
):
    clip, album, lyrics = (f"youtube:{each * 11}" for each in "cde")
    other, near = "youtube:ccccccccccC", "youtube:ddddddddddD"
    dashed = "youtube:-bCdEfGhIj_"
    track = AlbumTrack(album, "Four", None, None, None)
    rows = (
        VideoAlbumTrack("youtube:ggggggggggg", None),
        VideoAlbumTrack(clip, track),
        VideoAlbumTrack(other, replace(track, ref=near)),
        VideoAlbumTrack(lyrics, track),
    )
    start = State().put(AutoplayState(on=False, looked_up=rows))
    alone = replace(PINNED, qid="q6", ref="youtube:ggggggggggg")
    stay = (replace(PINNED, qid="q5", ref=other), alone)
    same = ((album, clip), (clip, album), (album, lyrics), (lyrics, album))
    for held, playing in (*same, (clip, lyrics), (dashed, dashed)):
        back = replace(BACK, video=held.removeprefix("youtube:"))
        moved = [replace(each, ref=held) for each in (PINNED, RADIO, back)]
        queue = QueueState(items=(*moved, *stay))
        dropped = drop_unpinned(start.put(queue), playing)
        assert dropped[QueueState].items == stay
