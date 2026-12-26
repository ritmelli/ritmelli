from dataclasses import replace

from ritmelli.features.autoplay.state import (
    AlbumTracksAsked,
    AutoplayState,
    TempoAsked,
    VideoTempo,
)
from ritmelli.features.library.state import LibraryState, Tempo
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.request.on_tracks_found import Requested
from ritmelli.features.request.on_tracks_found_test import (
    NEW,
    NEW_TRACK,
    ONE,
    Q1,
    R1,
    ZERO,
    asked,
    found,
)
from ritmelli.features.transition.state import NextChanged
from ritmelli.kernel import Outcome, State
from ritmelli.sources.effects import FindAlbumTrack, Hit, Similar

LINK = "youtube:https://www.youtube.com/live/abcdefghijk?si=deck"
STREAMED = Hit("youtube:abcdefghijk", "Set", 200.0, None, None)
SIMILAR = Entry("q2", "mock:two", "Two", similar=True)
QUEUED = Entry(
    "q5", NEW.ref, "New", 90.0, "Channel", "mock:thumb", video=NEW_TRACK.video
)


def test_a_request_queued_before_the_similar_entries_is_the_new_first() -> None:
    queue = QueueState(items=(SIMILAR,), next_qid=5)
    start = State().put(queue).put(PlaybackState(ZERO, "playing"))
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
    playing = State().put(PlaybackState(ZERO, "playing"))
    done = found(playing.put(AutoplayState(found=(clip,))), (NEW,), "queue")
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
    second = QueueState((SIMILAR, asked_for), next_qid=5)
    first = QueueState((replace(asked_for, pinned=True), Q1), next_qid=5)
    playing = State().put(PlaybackState(ZERO, "playing"))
    for queue, items in ((second, (QUEUED, SIMILAR)), (first, (QUEUED, Q1))):
        assert found(playing.put(queue), (NEW,), "queue") == Outcome(
            playing.put(QueueState(items, next_qid=6)),
            events=(NextChanged(), TempoAsked()),
            result=Requested("queued", "New", 1),
        )
    more = tuple(
        Similar(Hit(f"mock:more{at}", "More", None, None, None), "song")
        for at in range(20)
    )
    filling = playing.put(AutoplayState(found=more))
    filled, fresh = (
        found(filling.put(replace(first, items=items)), (NEW,), "queue")
        for items in (first.items, (Q1,))
    )
    assert filled.state[QueueState].items[2:] == fresh.state[QueueState].items[2:]
    left = State().put(replace(second, items=(SIMILAR,)))
    assert found(State().put(second), (NEW,), "queue") == asked(left, NEW_TRACK, "New")
    twice = playing.put(replace(first, items=(*first.items, replace(QUEUED, qid="q4"))))
    already = Requested("already_queued", "New", 3)
    assert found(twice, (NEW,), "queue") == Outcome(twice, result=already)
