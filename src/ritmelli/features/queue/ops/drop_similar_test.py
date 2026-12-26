from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState, VideoAlbumTrack
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.queue.ops.drop_similar import drop_similar, drop_unpinned
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import AlbumTrack

MINE = Entry("q1", "mock:one", "One")
LATER = Entry("q2", "mock:two", "Two")
SIMILAR = Entry("q3", "mock:three", "Three", similar=True)
PINNED = Entry("q4", "mock:four", "Four", similar=True, pinned=True)


def test_every_similar_entry_leaves_the_queue_and_the_built_order() -> None:
    queue = QueueState(
        items=(LATER, SIMILAR, MINE, PINNED),
        shuffle=True,
        built_order=("q3", "q1", "q4", "q2"),
    )
    left = QueueState(items=(LATER, MINE), shuffle=True, built_order=("q1", "q2"))
    assert drop_similar(State().put(queue)) == State().put(left)


def test_a_moved_similar_entry_stays_put_unless_it_is_the_video_that_plays() -> None:
    same = Entry("q5", "shelf:r1", "Same", similar=True, pinned=True)
    record = Record("r1", "Same", None, "aaaaaaaaaaa", None, None, "")
    shelf = State().put(LibraryState(shelf=(record,)))
    again = Entry("q6", "youtube:aaaaaaaaaaa", "Again")
    near = replace(PINNED, qid="q7", ref="youtube:aaaaaaaaaaA")
    order = ("q3", "q1", "q4", "q5", "q2", "q6", "q7")
    items = (PINNED, LATER, same, MINE, SIMILAR, again, near)
    queue = QueueState(items=items, shuffle=True, built_order=order)
    kept = (PINNED, LATER, MINE, again, near)
    built = ("q1", "q4", "q2", "q6", "q7")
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
    for held, playing in (*same, (clip, lyrics)):
        queue = QueueState(items=(replace(PINNED, ref=held), *stay))
        dropped = drop_unpinned(start.put(queue), playing)
        assert dropped[QueueState].items == stay
