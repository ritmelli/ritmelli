from dataclasses import replace

import pytest

from ritmelli.features.library.ops.ask_channel import ask_channel
from ritmelli.features.library.state import LibraryState, Record
from ritmelli.features.playback.state import PlaybackState, Track
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.transition.state import TransitionState
from ritmelli.kernel import Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import FindChannel

STEP = Wait(15.0, lane="library.channels")
DECK = Record("r1", "One", 200.0, "aaaaaaaaaaa", None, "Tide", "2000-01-01T00:00:00")
NEXT = replace(DECK, id="r2", youtube_id="bbbbbbbbbbb")
SAME_VIDEO = replace(NEXT, id="r3", title="Two again")
LAST = replace(DECK, id="r4", youtube_id="ccccccccccc")
SURE = replace(DECK, id="r5", youtube_id="ddddddddddd", from_youtube=True)
PRIVATE = replace(DECK, id="r6", youtube_id="private-keY", channel="nas")
OFF_QUEUE = replace(DECK, id="r7", youtube_id="eeeeeeeeeee")
SHELF = LibraryState((OFF_QUEUE, LAST, PRIVATE, SURE, SAME_VIDEO, NEXT, DECK))
REFS = ("youtube:eeeeeeeeeee", "shelf:gone", "shelf:r6", "shelf:r5", "shelf:r2")
AGAIN = ("shelf:r3", "shelf:r2", "shelf:r4")
ITEMS = tuple(Entry(ref, ref, "") for ref in (*REFS, *AGAIN))
PLAYING = PlaybackState(Track("shelf:r1", "One"), "playing")
START = State().put(SHELF).put(PLAYING).put(QueueState(items=ITEMS))


def test_the_deck_then_the_queue_ask_one_video_a_step_and_each_video_once() -> None:
    state, asked = START, ()
    for video in ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"):
        done = ask_channel(state)
        asked = (*asked, f"youtube:{video}")
        told = state.put(replace(SHELF, channels_asked=asked))
        assert done == Outcome(told, effects=(FindChannel(asked[-1]), STEP))
        state = done.state
    assert ask_channel(state) == Outcome(state, effects=(STEP,))
    again = state.put(replace(PLAYING, track=Track("shelf:r4", "Last")))
    assert ask_channel(again) == Outcome(again, effects=(STEP,))
    assert ask_channel(State()) == Outcome(State(), effects=(STEP,))
    empty_deck = START.put(PlaybackState())
    assert ask_channel(empty_deck).effects == (FindChannel("youtube:bbbbbbbbbbb"), STEP)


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
    free = held.put(PLAYING).put(TransitionState(stage="armed")).put(SHELF)
    assert ask_channel(free).effects == (FindChannel("youtube:aaaaaaaaaaa"), STEP)
