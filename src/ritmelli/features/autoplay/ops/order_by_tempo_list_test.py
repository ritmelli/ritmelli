from dataclasses import replace

import pytest

from ritmelli.features.autoplay.ops.order_by_tempo import order_by_tempo
from ritmelli.features.autoplay.ops.order_by_tempo_test import queued, similar
from ritmelli.features.autoplay.state import AutoplayState, VideoTempo
from ritmelli.features.library.state import LibraryState, Record, Tempo
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import State
from ritmelli.sources.effects import Hit, Similar

LINK = "youtube:https://www.youtube.com/live/abcdefghijk?si=deck"
LIVE = Entry("q1", LINK, "Live", video="abcdefghijk")


def test_a_pasted_live_link_in_the_queue_drops_its_video_from_the_radio_list() -> None:
    other = Entry("q2", "youtube:ccccccccccc", "Other", similar=True)
    found = (
        Similar(Hit("youtube:abcdefghijk", "Set", 200.0, None, None), "song"),
        Similar(Hit("youtube:ccccccccccc", "Other", 200.0, None, None), "song"),
    )
    start = State().put(QueueState(items=(LIVE, other))).put(AutoplayState(found=found))
    assert order_by_tempo(start).state[AutoplayState].found == (found[1],)


def test_the_radio_list_keeps_the_channel_that_its_song_got_in_the_queue() -> None:
    hits = [
        Hit(f"youtube:song{at:07}", f"Song {at}", 200.0, listed, None)
        for at, listed in enumerate((None, "Listed", None))
    ]
    items = tuple(
        Entry(f"s{at}", each.ref, each.title, 200.0, "Streamed", similar=True)
        for at, each in enumerate(hits[:2])
    )
    listing = AutoplayState(found=tuple(Similar(each, "song") for each in hits))
    start = State().put(QueueState(items=items)).put(listing)
    found = order_by_tempo(start).state[AutoplayState].found
    kept = (replace(hits[0], channel="Streamed"), *hits[1:])
    assert found == tuple(Similar(each, "song") for each in kept)


@pytest.mark.parametrize("on_shelf", [False, True])
def test_similar_entries_climb_from_the_tempo_of_a_queued_live_link(
    on_shelf: bool,
) -> None:
    slow = Entry("s1", "youtube:slow0000001", "Slow", 200.0, similar=True)
    near = Entry("s2", "youtube:near0000001", "Near", 200.0, similar=True)
    tempos = (
        VideoTempo(slow.ref, Tempo(140.0, 140.0)),
        VideoTempo(near.ref, Tempo(121.0, 121.0)),
    )
    end = Tempo(118.0, 120.0)
    shelf = (Record("r1", "Live", 180.0, "abcdefghijk", None, None, "", tempo=end),)
    measured = tempos if on_shelf else (*tempos, VideoTempo("youtube:abcdefghijk", end))
    library = LibraryState(shelf=shelf if on_shelf else ())
    start = (
        State()
        .put(QueueState(items=(LIVE, slow, near)))
        .put(AutoplayState(analyzed=measured))
        .put(library)
    )
    ordered = [each.qid for each in order_by_tempo(start).state[QueueState].items]
    assert ordered == ["q1", "s2", "s1"]


def test_a_similar_track_within_7_percent_counts_as_on_the_beat_and_8_does_not() -> (
    None
):
    tempos = {
        "deck": Tempo(100.0, 100.0),
        "near": Tempo(106.5, 100.0),
        "far": Tempo(108.0, 108.0),
    }
    items = (similar("far"), similar("u"), similar("near"))
    done = order_by_tempo(queued(items, tempos)).state[QueueState].items
    assert [each.qid for each in done] == ["near", "u", "far"]
