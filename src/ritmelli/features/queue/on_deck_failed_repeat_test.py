from dataclasses import replace

from pytest import mark

from ritmelli.features.playback.state import Anchor, PlaybackState
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_failed_test import (
    FORBIDDEN,
    LOADING,
    MOVED,
    STOPPED,
    TWO,
)
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.features.queue.tuning import FIRST_WAIT
from ritmelli.kernel import Effect, Message, Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve

SILENT = "the decoder gave no audio"
CUT = replace(
    LOADING,
    error=Message("devices.silent", {"name": "C920"}, "C920 is silent."),
    repeat=True,
    anchor=Anchor(0, 95.3),
    load_sent=True,
)
RETRYING = QueueState((Entry("q1", "mock:one", "One"),), retrying=TWO, retries=1)
NEXT = Resolve("mock:one", lane="deck.load")


@mark.parametrize("deck", (CUT, replace(CUT, status="paused")))
def test_with_repeat_on_a_retry_that_finds_no_sound_starts_the_song_over(
    deck: PlaybackState,
) -> None:
    start = State().put(RETRYING).put(deck)
    over = start.put(replace(deck, anchor=Anchor(0, 0.0), load_sent=False))
    assert deck_failed(start, replace(FORBIDDEN, reason=SILENT)) == Outcome(
        over, effects=(Resolve(TWO, lane="deck.load"),), events=MOVED
    )


@mark.parametrize(
    "deck,retrying,reason,effect",
    (
        (replace(CUT, anchor=Anchor(0, 0.0)), TWO, SILENT, NEXT),
        (replace(CUT, repeat=False), TWO, SILENT, NEXT),
        (CUT, None, SILENT, *STOPPED),
        (CUT, TWO, "timed out", Wait(FIRST_WAIT, lane="deck.load")),
    ),
)
def test_a_song_silent_from_0_off_repeat_not_retried_or_offline_never_starts_over(
    deck: PlaybackState, retrying: str | None, reason: str, effect: Effect
) -> None:
    start = State().put(replace(RETRYING, retrying=retrying)).put(deck)
    assert deck_failed(start, replace(FORBIDDEN, reason=reason)).effects == (effect,)
