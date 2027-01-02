import pytest

from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.state import (
    AutoplayState,
    SimilarAsked,
    TempoAsked,
    VideoAlbumTrack,
)
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_order_test import SHELF, VIDEO
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Event
from ritmelli.sources.effects import AlbumTrack, Hit, Similar
from ritmelli.testing import run


def test_the_list_drops_the_video_of_a_deleted_record_only_when_it_was_queued() -> None:
    refs = (VIDEO, "youtube:next0000001", "youtube:last0000001")
    songs = [Similar(Hit(ref, ref, 200.0, None, None), "song") for ref in refs[:2]]
    entries = tuple(Entry(ref, ref, ref, 200.0, similar=True) for ref in refs[:2])
    clips = [f"youtube:clip000000{n}" for n in range(3)]
    albums = [AlbumTrack(ref, ref, None, None, 200.0) for ref in (VIDEO, refs[2])]
    looked = tuple(map(VideoAlbumTrack, clips, [*albums, None]))
    clip = [Similar(Hit(ref, "clip", 200.0, None, None), "video") for ref in clips]
    found = (songs[0], clip[0], songs[1], clip[1])
    start = SHELF.put(AutoplayState(found=found, looked_up=looked))
    mine = (Entry("q0", "shelf:r2", "Gone"), *entries[1:])
    queued = run(start.put(QueueState(items=entries)), Delete("r2")).state
    listed = run(start.put(QueueState(items=entries[1:])), Delete("r2")).state
    by_shelf = run(start.put(QueueState(items=mine)), Delete("r2")).state
    states = (queued, listed, by_shelf)
    queues = [order_by_tempo(each).state[QueueState] for each in states]
    after = [[each.ref for each in queue.items] for queue in queues]
    assert after == [[*refs[1:]], [*refs], [*refs[1:]]]


@pytest.mark.parametrize(
    ("record", "events", "refused"),
    [
        ("r2", (TempoAsked(), SimilarAsked()), (VIDEO, "youtube:album000001")),
        ("r1", (NextChanged(), TempoAsked()), ()),
    ],
)
def test_a_similar_entry_that_leaves_with_its_record_stays_out_and_asks_to_fill_its_place(
    record: str, events: tuple[Event, ...], refused: tuple[str, ...]
) -> None:
    mine = Entry("q0", "shelf:r1", "File")
    gone = Entry("q1", VIDEO, "Gone", 200.0, similar=True)
    stays = Entry("q2", "youtube:stay0000001", "Stays", 200.0, similar=True)
    queue = QueueState(items=(mine, gone, stays))
    album = AlbumTrack("youtube:album000001", "Album", None, None, 200.0)
    found = (Similar(Hit(album.ref, "Album", 200.0, None, None), "song"),)
    listed = AutoplayState(found=found, looked_up=(VideoAlbumTrack(VIDEO, album),))
    done = run(SHELF.put(listed).put(queue), Delete(record))
    assert (done.events, done.state[AutoplayState].refused) == (events, refused)
    assert album.ref not in {each.ref for each in done.state[QueueState].items}
