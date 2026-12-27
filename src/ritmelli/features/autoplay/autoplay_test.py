from dataclasses import replace

from ritmelli.features.autoplay.autoplay import Autoplay
from ritmelli.features.autoplay.on_similar_found_test import RECORD
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import AnalysisAsked, LibraryState
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState, SimilarOrderedAfterEnd
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import FindAlbumTrack, FindSimilar, Hit, Resolve, Similar
from ritmelli.storage.effects import SaveSettings
from ritmelli.testing import run

MINE = Entry("q1", "mock:one", "One")
SIMILAR = Entry("q2", "mock:two", "Two", similar=True)
QUEUE = QueueState(items=(SIMILAR, MINE))
VIDEO = "youtube:abcdefghijk"
ASKED = FindSimilar(VIDEO, 50, 60.0, 600.0, lane="autoplay.similar")


def test_off_takes_the_similar_entries_out_and_saves_it_off() -> None:
    moved = replace(SIMILAR, qid="q3", ref="mock:three", pinned=True)
    queue = QueueState(items=(SIMILAR, MINE, moved))
    start = State().put(queue).put(AutoplayState(refused=("mock:gone",)))
    assert run(start, Autoplay(on=False)) == Outcome(
        State()
        .put(QueueState(items=(MINE,)))
        .put(AutoplayState(on=False, refused=("mock:gone",))),
        effects=(SaveSettings("autoplay.on", False),),
        events=(NextChanged(),),
    )
    left = Similar(Hit(VIDEO, "Left", 200.0, "Left", None), "video")
    asking = AutoplayState(found=(left,), last_similar=VIDEO, asking_similar=True)
    waiting = State().put(PlaybackState()).put(asking)
    waiting = waiting.put(QueueState(shuffle=True, stopped_empty=True))
    done = run(waiting, Autoplay(on=False))
    assert done.state == waiting.put(replace(asking, on=False)).put(
        QueueState(shuffle=True)
    )
    assert done.events == ()


def test_on_keeps_the_queue_saves_it_on_and_measures_a_track_past_its_wait() -> None:
    on = (Autoplay.EXAMPLE or {}).get("on")
    assert isinstance(on, bool)
    deck = PlaybackState(Track(VIDEO, "Video", 240.0), "paused")
    start = State().put(QUEUE).put(deck).put(AutoplayState(on=False, settled=True))
    measured = Resolve(VIDEO, lane="autoplay.tempo")
    assert run(start, Autoplay(on)) == Outcome(
        start.put(
            AutoplayState(
                analyzing=VIDEO,
                analyzing_duration=240.0,
                settled=True,
                asking_similar=True,
            )
        ),
        effects=(SaveSettings("autoplay.on", True), ASKED, measured),
    )


def test_on_fills_from_the_list_tells_an_ended_deck_and_asks_with_none_left() -> None:
    deck = PlaybackState(Track("shelf:r1", "One", 200.0), "ended")
    left = Similar(Hit("youtube:left0000001", "Left", 200.0, "Left", None), "video")
    listed = AutoplayState(found=(left,), last_similar=VIDEO, settled=True)
    shelf = LibraryState(shelf=(RECORD,))
    start = State().put(QUEUE).put(deck).put(listed).put(shelf)
    added = Entry("q0", left.hit.ref, "Left", 200.0, "Left", similar=True, kind="video")
    added = replace(added, from_youtube=True)
    lookup = FindAlbumTrack(left.hit, "video")
    again = Wait(1.0, lane="autoplay.tempo")
    assert run(start, Autoplay(on=True)) == Outcome(
        start.put(QueueState(items=(*QUEUE.items, added), next_qid=1)).put(
            replace(listed, asking_similar=True, looking_up=(left.hit.ref,))
        ),
        effects=(SaveSettings("autoplay.on", True), ASKED, lookup, again),
        events=(SimilarOrderedAfterEnd(), AnalysisAsked(RECORD)),
    )
    skipped = start.put(PlaybackState()).put(replace(QUEUE, stopped_empty=True))
    waiting = run(skipped, Autoplay(on=True))
    assert waiting.state[QueueState].stopped_empty
    assert SimilarOrderedAfterEnd() in waiting.events
