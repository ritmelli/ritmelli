from dataclasses import replace

from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.ops.unmeasured import unmeasured
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.delete import Delete
from ritmelli.features.library.delete_test import undo
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import Hit, Similar
from ritmelli.storage.effects import DeleteAudio, SaveShelf, SaveTempos
from ritmelli.testing import run

ADDED = "2000-01-01T00:00:00"
FILE = Record("r1", "File", 200.0, None, None, None, ADDED, tempo=Tempo(99.0, 99.0))
GONE = Record(
    "r2", "Gone", 200.0, "gone0000001", None, None, ADDED, tempo=Tempo(101.0, 101.0)
)
VIDEO = "youtube:gone0000001"
DECK = Track("youtube:deck0000001", "Deck")
BELOW = VideoTempo("youtube:below000001", Tempo(99.0, 99.0))
SHELF = State().put(LibraryState(shelf=(FILE, GONE))).put(PlaybackState(DECK))


def test_a_deleted_record_before_the_similar_entries_orders_them_again() -> None:
    slow = Record(
        "r1", "Slow", 200.0, None, None, None, ADDED, tempo=Tempo(118.0, 120.0)
    )
    late = Record("r2", "Late", 200.0, None, None, None, ADDED)
    near = Entry("q3", "youtube:near0000001", "Near", 200.0, similar=True)
    fast = Entry("q4", "youtube:fast0000001", "Fast", 200.0, similar=True)
    tempos = (VideoTempo(near.ref, Tempo(121.0, 121.0)),)
    items = (
        Entry("q1", "shelf:r1", "Slow"),
        Entry("q2", "shelf:r2", "Late"),
        fast,
        near,
    )
    start = State().put(LibraryState(shelf=(slow, late))).put(QueueState(items=items))
    left = run(start.put(AutoplayState(analyzed=tempos)), Delete("r2")).state
    assert [each.qid for each in left[QueueState].items] == ["q1", "q3", "q4"]


def test_the_radio_brings_the_video_of_a_deleted_record_with_its_tempo() -> None:
    deck = VideoTempo(DECK.ref, Tempo(100.0, 100.0))
    start = SHELF.put(AutoplayState(analyzed=(deck, BELOW)))
    radio = tuple(
        Similar(Hit(ref, ref, 200.0, None, None), "song") for ref in (BELOW.ref, VIDEO)
    )
    left = run(start, Delete("r2")).state
    found = order_by_tempo(left.put(replace(left[AutoplayState], found=radio))).state
    assert [each.ref for each in found[QueueState].items] == [VIDEO, BELOW.ref]
    assert unmeasured(found) == {}


def test_the_tempo_of_the_record_takes_the_place_of_the_measure_of_its_video() -> None:
    stream = VideoTempo(VIDEO, Tempo(140.0, 140.0))
    start = SHELF.put(AutoplayState(analyzed=(stream, BELOW)))
    no_video = run(start, Delete("r1")).state
    assert no_video[AutoplayState] == start[AutoplayState]
    left = run(start, Delete("r2"))
    rows = (BELOW, VideoTempo(VIDEO, GONE.tempo))
    assert left.state[AutoplayState].analyzed == rows
    gone = DeleteAudio("r2", in_use=False)
    assert left.effects == (SaveShelf((FILE,)), SaveTempos(rows), undo("r2"), gone)
