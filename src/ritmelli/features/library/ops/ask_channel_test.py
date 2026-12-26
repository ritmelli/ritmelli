from dataclasses import replace

import pytest

from ritmelli.features.library.on_download_failed_test import RUNNING
from ritmelli.features.library.ops.ask_channel import ask_channel
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.library.tuning import CHANNEL_STEP
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import FindChannel

STEP = Wait(CHANNEL_STEP, lane="library.channels")
DECK = Record("r1", "One", 200.0, "aaaaaaaaaaa", None, "Tide", "2000-01-01T00:00:00")
NEXT = replace(DECK, id="r2", youtube_id="bbbbbbbbbbb")
SAME_VIDEO = replace(NEXT, id="r3", title="Two again")
LAST = replace(DECK, id="r4", youtube_id="ccccccccccc")
SURE = replace(DECK, id="r5", youtube_id="ddddddddddd", from_youtube=True)
PRIVATE = replace(DECK, id="r6", youtube_id="private-keY", channel="nas")
OFF_QUEUE = replace(DECK, id="r7", youtube_id="eeeeeeeeeee")
CAPITAL = replace(DECK, id="aaaaaaaaaaA", youtube_id="aaaaaaaaaaA")
HEARD = replace(CAPITAL, duration=None, quick=True, cover_looked_up=True)
SHELF = LibraryState(
    (OFF_QUEUE, LAST, PRIVATE, SURE, SAME_VIDEO, NEXT, DECK),
    downloads=(RUNNING,),
    unread=("library/loudness.json",),
    analyzing="r4",
)
REFS = ("youtube:eeeeeeeeeee", "shelf:gone", "shelf:r6", "shelf:r5", "shelf:r2")
AGAIN = ("shelf:r3", "shelf:r2", "mock:one")
ITEMS = (
    *(Entry(ref, ref, "") for ref in (*REFS, *AGAIN)),
    Entry("q9", "shelf:r4", "", similar=True),
)
QUEUE = QueueState(items=ITEMS, history=(Track("shelf:r7", "Off"),))
PLAYING = PlaybackState(Track("shelf:r1", "One"), "playing")
HOLDS_NOTHING = (
    (PLAYING, TransitionState(stage="waiting")),
    (replace(PLAYING, status="paused", repeat=True), TransitionState(stage="due")),
    (replace(PLAYING, status="ended"), TransitionState(stage="overlap")),
)
ARMED = TransitionState(stage="armed")
START = State().put(SHELF).put(PLAYING).put(QUEUE).put(ARMED)


def test_the_deck_then_the_queue_ask_one_video_a_step_and_each_video_once() -> None:
    state, asked = START, ()
    videos = ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc")
    for video, (deck, transition) in zip(videos, HOLDS_NOTHING, strict=True):
        state = state.put(deck).put(transition)
        done = ask_channel(state)
        asked = (*asked, f"youtube:{video}")
        told = state.put(replace(SHELF, channels_asked=asked))
        assert done == Outcome(told, effects=(FindChannel(asked[-1]), STEP))
        state = done.state
    assert ask_channel(state) == Outcome(state, effects=(STEP,))
    empty_deck = START.put(PlaybackState()).put(QueueState(items=ITEMS[-1:]))
    assert ask_channel(empty_deck).effects == (FindChannel("youtube:ccccccccccc"), STEP)
    all_queued = START.put(PlaybackState())
    assert ask_channel(all_queued).effects == (FindChannel("youtube:bbbbbbbbbbb"), STEP)
    assert ask_channel(State()) == Outcome(State(), effects=(STEP,))
    loading = replace(PLAYING, status="loading", starting=True, load_sent=True)
    assert ask_channel(START.put(loading)).effects == (STEP,)
    assert ask_channel(START.put(replace(PLAYING, status="loading"))).effects == (STEP,)
    more = replace(SHELF, shelf=(*SHELF.shelf, HEARD), channels_asked=asked)
    later = PlaybackState(Track("shelf:aaaaaaaaaaA", "Later"), "paused", repeat=True)
    state = State().put(more).put(later).put(QueueState((Entry("q1", "shelf:r7", ""),)))
    for video in ("aaaaaaaaaaA", "eeeeeeeeeee"):
        done = ask_channel(state)
        assert done.effects == (FindChannel(f"youtube:{video}"), STEP)
        state = done.state
    assert ask_channel(state.put(PLAYING)).effects == (STEP,)


@pytest.mark.parametrize(
    "busy",
    [
        replace(PLAYING, status="paused", starting=True),
        TransitionState(stage="finding"),
        TransitionState(stage="planning"),
        replace(SHELF, youtube_down=True),
        replace(SHELF, unread=("library/shelf.json",)),
    ],
)
def test_nothing_is_asked_nor_taken_as_asked_before_the_music_or_with_no_use(
    busy: PlaybackState | TransitionState | LibraryState,
) -> None:
    held = START.put(busy)
    assert ask_channel(held) == Outcome(held, effects=(STEP,))
