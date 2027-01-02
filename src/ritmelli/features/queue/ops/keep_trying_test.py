from dataclasses import replace

from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import Download, LibraryState, Record
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_audio_missing import audio_missing
from ritmelli.features.queue.on_audio_missing_test import MISSING
from ritmelli.features.queue.on_deck_failed_test import MOVED
from ritmelli.features.queue.on_similar_ordered_after_end_test import entry
from ritmelli.features.queue.ops.change_copies import change_copies
from ritmelli.features.queue.ops.forget import forget
from ritmelli.features.queue.ops.keep_trying import keep_trying, make_way
from ritmelli.features.queue.ops.no_retries import ends_internet_wait
from ritmelli.features.queue.ops.retire import HISTORY, PLAYED, retire
from ritmelli.features.queue.ops.stream_failed_test import DROPPED, LOADING, VIDEO
from ritmelli.features.queue.ops.went_on import went_on
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.features.queue.tuning import FIRST_WAIT
from ritmelli.features.window.state import WindowState
from ritmelli.kernel import Message, Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.storage.effects import FindAudio

DOWN = "<urlopen error [Errno 11001] getaddrinfo failed>"
AGAIN = (Wait(FIRST_WAIT, lane="deck.load"),)
SIMILAR = entry("q1", "similar0001")
NEAR = replace(entry("q5", "similar0002"), pinned=True)
MINE = Entry("q2", "youtube:queued00001", "Mine")
OTHER = Entry("q4", "youtube:queued00002", "Other")
SAVED = Entry("q3", "shelf:r1", "Saved")
RETRYING = QueueState(retrying=VIDEO, retries=1)
WAITS = Waiting(DROPPED, 200.0, 1)
PAUSED = replace(LOADING, status="paused")
PLACED = Waiting(Track(MINE.ref, "Mine"), 0.0, entry=MINE)
FILLED = replace(PLACED.track, video="queued00001")
SOUGHT = PlaybackState(FILLED, "loading", anchor=Anchor(0, 30.0), starting=True)
NEW = {"title": "New"}
LINKED = Record("r1", "Saved", 200.0, "r1", None, None, "", link="https://a.example/1")
SHELF = State().put(LibraryState((LINKED, replace(LINKED, id="r2")))).put(QueueState())
SECOND = Entry("q6", "shelf:r2", "Second")


def _saved_and_gone(ref: str, /) -> tuple[State, State]:
    record = Record("r1", "Mine", 200.0, "queued00001", None, None, "")
    job = Download(ref, "download", "Mine", "done", 1.0, None, "r1", False, 0.0)
    saved = State().put(LibraryState(shelf=(record,), downloads=(job,)))
    went = went_on(saved.put(QueueState((replace(MINE, ref=ref),))))
    assert went is not None
    return went.state, audio_missing(went.state, MISSING).state


SAVED_AND_GONE = (*_saved_and_gone(MINE.ref), *_saved_and_gone("youtube:link"))


def test_the_dropped_song_waits_at_its_second_when_nothing_can_play() -> None:
    failed = replace(LOADING, error=Message("queue.empty", {}, ""), load_sent=True)
    for items, deck, closing in (
        ((), failed, False),
        ((MINE, SIMILAR), LOADING, False),
        ((SIMILAR,), replace(LOADING, repeat=True), False),
        ((SIMILAR,), LOADING, True),
        ((SIMILAR, SAVED), PAUSED, False),
    ):
        start = State().put(WindowState(closing=closing)).put(deck)
        done = keep_trying(start.put(replace(RETRYING, items=items)), DOWN)
        kept = start.put(replace(deck, error=None, load_sent=False))
        kept = kept.put(QueueState(items=items, waiting=WAITS))
        assert done == Outcome(kept, effects=() if deck == PAUSED else AGAIN)
    for state in SAVED_AND_GONE:
        done = keep_trying(state, DOWN)
        assert done and done.effects == AGAIN
        assert done.state[QueueState].items == ()
    assert keep_trying(State().put(LOADING), DOWN) is None


def test_a_recommendation_that_fails_leaves_all_but_the_wait_as_before() -> None:
    own, similar = replace(DROPPED, ref=SIMILAR.ref), replace(DROPPED, similar=True)
    link = Track("youtube:https://a.example/live", "Link", 300.0)
    history = tuple(Track(f"mock:{n}", "Old") for n in range(int(HISTORY)))
    played = (*(f"youtube:{n:011d}" for n in range(1, int(PLAYED))), VIDEO)
    queue = QueueState((SIMILAR, NEAR), history, True, ("q1", "q5"), played)
    for song in (own, similar, link, replace(link, video="linked00001")):
        start = State().put(AutoplayState()).put(replace(LOADING, track=song))
        retrying = replace(queue, retrying=song.ref, retries=1)
        tried = keep_trying(start.put(retrying), DOWN)
        assert tried is not None and tried.events == MOVED
        plays = tried.state.put(retire(start.put(queue))[0][QueueState])
        forgot = tried.state.put(replace(tried.state[QueueState], waiting=WAITS))
        for ended, usual in (
            (ends_internet_wait(tried.state), plays),
            (ends_internet_wait(forgot), plays),
            (retire(tried.state)[0], retire(plays)[0]),
        ):
            left, right = ended[QueueState], usual[QueueState]
            assert (left.history, left.played) == (right.history, right.played)
        after = start.put(replace(queue, waiting=replace(WAITS, track=song)))
        was, now = (change_copies(each, lambda _: NEW) for each in (tried.state, after))
        for ref in (NEAR.ref, SIMILAR.ref):
            done = keep_trying(forget(was, ref), DOWN)
            assert done == Outcome(forget(now, ref), effects=AGAIN, events=MOVED)
        deck, left = tried.state[PlaybackState], tried.state[QueueState]
        held = tried.state.put(replace(deck, status="paused", repeat=True))
        added = replace(left, items=(NEAR, MINE), history=queue.history)
        kept = replace(after[QueueState], items=(NEAR, MINE, SIMILAR))
        on_pause = after.put(replace(PAUSED, track=song, repeat=True)).put(kept)
        assert keep_trying(held.put(added), DOWN) == Outcome(on_pause, events=MOVED)
        off = held.put(AutoplayState(on=False)).put(replace(left, items=()))
        alone = keep_trying(off, DOWN)
        assert alone is not None and alone.state[QueueState].items == ()


def test_a_saved_song_goes_in_ahead_and_a_queued_one_waits_in_the_queue() -> None:
    alone = State().put(SOUGHT).put(QueueState(items=(SIMILAR,), waiting=PLACED))
    waiting = QueueState((SIMILAR,), waiting=replace(PLACED, seconds=30.0, tries=1))
    assert keep_trying(alone, DOWN) == Outcome(alone.put(waiting), effects=AGAIN)
    left = QueueState(items=(MINE,), history=(DROPPED,), played=(VIDEO,))
    both = alone.put(replace(waiting, items=(OTHER, SAVED)))
    pinned = replace(SIMILAR, pinned=True)
    came = replace(left, items=(OTHER, SAVED), waiting=Waiting(DROPPED, 0.0, 0, pinned))
    for start, after in (
        (State().put(LOADING).put(replace(RETRYING, items=(MINE, SAVED))), left),
        (both.put(AutoplayState(on=False)), QueueState((MINE, OTHER))),
        (alone.put(came), replace(left, items=(pinned, OTHER))),
    ):
        went = keep_trying(start, DOWN)
        assert went and went.effects == (FindAudio("r1", lane="deck.load"),)
        assert went.state[QueueState] == after


def test_a_saved_song_that_comes_takes_the_deck_only_of_a_song_that_waits() -> None:
    waits = State().put(SOUGHT).put(QueueState(waiting=replace(PLACED, tries=1)))
    way = make_way(waits, SAVED.ref)
    assert (way[PlaybackState].status, way[QueueState].items) == ("ended", (MINE,))
    assert make_way(forget(waits, MINE.ref), SAVED.ref)[QueueState].items == ()
    starts, paused = replace(SOUGHT, load_sent=True), replace(SOUGHT, status="paused")
    for each in (QueueState(waiting=PLACED), starts, paused):
        assert make_way(waits.put(each), SAVED.ref) == waits.put(each)
    assert make_way(waits, OTHER.ref) == waits
