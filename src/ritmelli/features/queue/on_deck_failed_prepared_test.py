from dataclasses import replace

import pytest

from ritmelli.audio.effects import PREPARED, DeckFailed, DeckStarted, LoadDeck
from ritmelli.features.autoplay.state import AutoplayState
from ritmelli.features.library.state import LibraryState, Record, VideoLoudness
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_failed_test import MOVED
from ritmelli.features.queue.on_deck_started import deck_started
from ritmelli.features.queue.ops.keep_trying import keep_trying
from ritmelli.features.queue.ops.keep_trying_test import (
    AGAIN,
    DOWN,
    MINE,
    PAUSED,
    RETRYING,
    SAVED,
    SIMILAR,
)
from ritmelli.features.queue.ops.retire import HISTORY
from ritmelli.features.queue.ops.retry import retry
from ritmelli.features.queue.ops.stream_failed_test import DROPPED, LOADING, VIDEO
from ritmelli.features.queue.state import Entry, QueueState, Waiting
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, Result, State
from ritmelli.storage.effects import FindAudio

READ = TransitionState(stage="planning")
ARMED = TransitionState(stage="armed")
FOUND = AutoplayState(last_similar="youtube:before00001", found_of=VIDEO)
LINKED = replace(MINE, video="linked00001", duration=100.0)
HEARD = replace(SIMILAR, video="heard000001", duration=100.0)
WEB = replace(SAVED, qid="q9", ref="shelf:r9", video="123456789", duration=100.0)
SITE = Record("r9", "Web", 100.0, WEB.video, None, None, "", lufs=-9, link="https://a")
LOUD = LibraryState(
    shelf=(Record("r2", "Mine", 100.0, "linked00001", None, None, ""), SITE),
    loudness=tuple(VideoLoudness(r, -9.0) for r in ("youtube:linked00001", HEARD.ref)),
)
UNPINNED = replace(SIMILAR, qid="q5", ref="youtube:similar0002")
SHELF = (FindAudio("r1", lane="deck.load"),)


def dropped(*items: Entry) -> State:
    order = tuple(each.qid for each in items)
    queue = replace(RETRYING, items=items, retries=2, shuffle=True, built_order=order)
    return State().put(FOUND).put(LOADING).put(READ).put(LOUD).put(queue)


def failed(start: State, stream: str = PREPARED) -> Outcome[Result]:
    tried = keep_trying(start, DOWN)
    assert tried
    return deck_failed(tried.state, DeckFailed(LoadDeck(stream, 0, False, None), ""))


def test_a_cut_keeps_what_was_read_of_the_next_song_while_the_stream_is_asked() -> None:
    playing = State().put(PlaybackState(DROPPED, "playing"))
    read, armed = (retry(playing.put(each), 200.0) for each in (READ, ARMED))
    assert read and armed and (read.events, armed.events) == ((), MOVED)


@pytest.mark.parametrize("head", (LINKED, HEARD, WEB))
def test_what_was_read_of_the_next_song_plays_first_and_the_queue_follows_its_start(
    head: Entry,
) -> None:
    video = f"youtube:{head.video}"
    tried = keep_trying(dropped(head, SAVED, UNPINNED), DOWN)
    read = LoadDeck(PREPARED, 0, False, -9, video, retry_before=95, lane="deck.load")
    assert tried and (tried.effects, tried.events) == ((read,), MOVED)
    deck, order = tried.state[PlaybackState], (SAVED.qid, UNPINNED.qid)
    assert deck.track and (deck.track.ref, deck.load_sent) == (head.ref, True)
    left = QueueState((SAVED, UNPINNED), (DROPPED,), True, order, (VIDEO,))
    waiting = Waiting(DROPPED, 200.0, entry=head)
    assert tried.state[QueueState] == replace(left, waiting=waiting)
    assert tried.state[AutoplayState] == FOUND
    started = deck_started(tried.state, DeckStarted(read, 0, 0.0)).state
    alone = replace(left, items=(SAVED,), built_order=(SAVED.qid,))
    assert started[QueueState] == (alone if head == LINKED else left)
    followed = started[AutoplayState]
    song = video if head == LINKED else VIDEO
    similar = video if head.similar else FOUND.last_similar
    assert (followed.found_of, followed.last_similar) == (song, similar)
    assert retry(started, 94.5)


def test_a_next_song_that_gives_no_audio_goes_back_with_the_queue_as_it_was() -> None:
    for head in (MINE, replace(MINE, ref=VIDEO)):
        queue = dropped(head, UNPINNED)[QueueState]
        full = replace(queue, history=(DROPPED,) * int(HISTORY), played=(VIDEO,))
        start, waiting = dropped().put(full), Waiting(DROPPED, 200.0, 1)
        waits = replace(start[QueueState], retrying=None, retries=0, waiting=waiting)
        assert failed(start) == Outcome(start.put(waits), effects=AGAIN, events=MOVED)
    assert failed(dropped(SIMILAR, SAVED)).effects == SHELF
    assert failed(dropped(MINE), "memory:mine").rejected


def test_the_cut_song_waits_on_pause_and_a_plan_that_was_armed_is_not_read() -> None:
    paused = keep_trying(dropped(MINE).put(PAUSED), DOWN)
    assert paused and paused.state[PlaybackState] == PAUSED
    armed = keep_trying(dropped(MINE, SAVED).put(ARMED), DOWN)
    assert armed and armed.effects == SHELF
