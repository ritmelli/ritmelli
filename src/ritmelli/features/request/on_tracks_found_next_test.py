from dataclasses import replace

from ritmelli.features.autoplay.state import (
    AlbumTracksAsked,
    AutoplayState,
    TempoAsked,
    VideoTempo,
)
from ritmelli.features.library.state import LibraryState, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.ops.draw import draw
from ritmelli.features.queue.ops.take import take
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.request.on_tracks_found import Requested
from ritmelli.features.request.on_tracks_found_test import (
    NEW,
    NEW_TRACK,
    ONE,
    Q1,
    QUEUED,
    R1,
    SIMILAR,
    ZERO,
    asked,
    found,
)
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import FindAlbumTrack, Hit, Similar

LINK = "youtube:https://www.youtube.com/live/abcdefghijk?si=deck"
STREAMED = Hit("youtube:abcdefghijk", "Set", 200.0, None, None)
PLAYING = State().put(PlaybackState(ZERO, "playing"))


def test_a_request_queued_before_the_similar_entries_is_the_new_first() -> None:
    queue = QueueState(items=(SIMILAR,), next_qid=5)
    start = PLAYING.put(queue)
    queued = QueueState(items=(QUEUED, SIMILAR), next_qid=6)
    assert found(start, (NEW,), "queue") == Outcome(
        start.put(queued),
        events=(NextChanged(), TempoAsked()),
        result=Requested("queued", "New", 1),
    )


def test_a_request_queued_before_the_similar_entries_orders_them_from_its_end() -> None:
    near = Entry("q1", "youtube:near0000001", "Near", 200.0, similar=True)
    fast = Entry("q2", "youtube:fast0000001", "Fast", 200.0, similar=True)
    tempos = (VideoTempo(fast.ref, Tempo(140.0, 140.0)),)
    late = LibraryState(shelf=(replace(R1, tempo=Tempo(139.0, 139.0)),))
    start = State().put(QueueState(items=(near, fast), next_qid=5)).put(late)
    start = start.put(PlaybackState(ZERO, "playing")).put(
        AutoplayState(analyzed=tempos)
    )
    items = found(start, (ONE,), "queue").state[QueueState].items
    assert [each.qid for each in items] == ["q5", "q2", "q1"]


def test_a_request_queued_brings_a_clip_of_the_list_and_asks_its_album_track() -> None:
    clip = Similar(Hit("youtube:clip0000001", "Clip", 200.0, None, None), "video")
    done = found(PLAYING.put(AutoplayState(found=(clip,))), (NEW,), "queue")
    assert done.events[-1] == AlbumTracksAsked((FindAlbumTrack(clip.hit, "video"),))


def test_a_pasted_live_link_on_the_deck_is_the_video_its_stream_gave() -> None:
    deck = Track(LINK, "Live", video="abcdefghijk")
    start = State().put(PlaybackState(deck, "playing"))
    already = Requested("already_playing", "Set", None)
    assert found(start, (STREAMED,), "now") == Outcome(start, result=already)
    other = found(start, (STREAMED, NEW), "now another")
    assert other == asked(start, NEW_TRACK, "New")


def test_a_pasted_live_link_in_the_queue_is_the_video_its_stream_gave() -> None:
    queue = QueueState(items=(Entry("q1", LINK, "Live", video="abcdefghijk"),))
    start = State().put(queue)
    already = Requested("already_queued", "Set", 1)
    assert found(start, (STREAMED,), "queue") == Outcome(start, result=already)
    other = found(start, (STREAMED, NEW), "now another")
    assert other == asked(start, NEW_TRACK, "New")


def test_a_similar_entry_asked_for_is_queued_as_a_new_hit_once_or_plays_now() -> None:
    asked_for = Entry("q3", NEW.ref, "New", similar=True, seed_title="Zero")
    chosen, moved = replace(QUEUED, qid="q3"), replace(SIMILAR, pinned=True)
    second = QueueState((moved, asked_for), shuffle=True, built_order=("q2", "q3"))
    alone = replace(second, items=(moved,), built_order=("q2",))
    drawn = replace(alone, seed=draw(0, 1)[1])
    ahead = replace(drawn, items=(chosen, moved), built_order=("q2", "q3"))
    first = QueueState((replace(asked_for, pinned=True), Q1), next_qid=5)
    swapped, left = replace(first, items=(chosen, Q1)), replace(first, items=(Q1,))
    last = QueueState((SIMILAR, Q1, asked_for), next_qid=5)
    behind = replace(last, items=(SIMILAR, Q1, chosen))
    pinned = replace(asked_for, pinned=True)
    tail = replace(last, items=(SIMILAR, pinned))
    raised = replace(last, items=(chosen, SIMILAR))
    near, far = (
        replace(last, items=each)
        for each in ((Q1, pinned, SIMILAR), (Q1, SIMILAR, pinned))
    )
    kept = replace(last, items=(Q1, chosen, SIMILAR))
    went_back = replace(first, items=(asked_for, Q1))
    mixed = replace(second, items=(SIMILAR, asked_for, Q1))
    late = replace(mixed, built_order=("q1", "q2", "q3"))
    early = replace(mixed, built_order=("q3", "q1", "q2"))
    stayed = replace(drawn, items=(SIMILAR, chosen, Q1), built_order=("q1", "q3", "q2"))
    apart = replace(drawn, items=(SIMILAR, Q1), built_order=("q1", "q2"))
    top = replace(mixed, items=(pinned, Q1), built_order=("q1", "q3"))
    topped = replace(drawn, items=(chosen, Q1), built_order=("q1", "q3"))
    under = replace(second, items=(SIMILAR, asked_for))
    over = replace(drawn, items=(chosen, SIMILAR), built_order=("q3", "q2"))
    ten, ten_stayed = (
        replace(
            queue,
            items=(SIMILAR, replace(each, qid="q10"), Q1),
            built_order=tuple(order.split()),
        )
        for queue, each, order in (
            (mixed, asked_for, "q1 q2 q10"),
            (stayed, chosen, "q1 q10 q2"),
        )
    )
    for queue, after, handed_over, changed, position in (
        (second, ahead, drawn, (NextChanged(),), 1),
        (first, swapped, left, (NextChanged(swapped=True),), 1),
        (last, behind, replace(last, items=(SIMILAR, Q1)), (), 3),
        (tail, raised, replace(last, items=(SIMILAR,)), (NextChanged(),), 1),
        (near, kept, replace(last, items=(Q1, SIMILAR)), (), 2),
        (went_back, swapped, left, (NextChanged(swapped=True),), 1),
        (late, stayed, apart, (), 2),
        (early, replace(stayed, built_order=early.built_order), apart, (), 2),
        (far, kept, replace(last, items=(Q1, SIMILAR)), (), 2),
        (
            top,
            topped,
            replace(drawn, items=(Q1,), built_order=("q1",)),
            (NextChanged(swapped=True),),
            1,
        ),
        (under, over, replace(drawn, items=(SIMILAR,)), (NextChanged(),), 1),
        (ten, ten_stayed, apart, (), 2),
    ):
        qid = next(each.qid for each in queue.items if each.ref == NEW.ref)
        done = found(PLAYING.put(queue), (NEW,), "queue")
        assert take(done.state, qid) == (PLAYING.put(handed_over), NEW_TRACK)
        assert done == Outcome(
            PLAYING.put(after),
            events=(*changed, TempoAsked()),
            result=Requested("queued", "New", position),
        )
    more = tuple(
        Similar(Hit(f"mock:more{at}", "More", None, None, None), "song")
        for at in range(20)
    )
    filling = PLAYING.put(AutoplayState(found=more))
    filled, fresh = (
        found(filling.put(queue), (NEW,), "queue")
        for queue in (first, replace(left, next_qid=4))
    )
    assert filled.state[QueueState].items[2:] == fresh.state[QueueState].items[2:]
    plays_now = asked(State().put(alone), NEW_TRACK, "New")
    assert found(State().put(second), (NEW,), "queue") == plays_now
    twice = PLAYING.put(replace(first, items=(*first.items, replace(QUEUED, qid="q4"))))
    already = Requested("already_queued", "New", 3)
    assert found(twice, (NEW,), "queue") == Outcome(twice, result=already)
