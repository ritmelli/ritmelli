from dataclasses import replace

from pytest import mark

from ritmelli.audio.effects import NO_AUDIO, DeckFailed, LoadDeck
from ritmelli.features.playback.state import Anchor, PlaybackState, Track
from ritmelli.features.queue.on_deck_ended_test import Q1
from ritmelli.features.queue.on_deck_failed import deck_failed
from ritmelli.features.queue.on_deck_failed_test import LOADING, MOVED, STOPPED, TWO
from ritmelli.features.queue.state import QueueState
from ritmelli.kernel import Effect, Message, Outcome, State
from ritmelli.sources.effects import Resolve

SILENT = DeckFailed(LoadDeck("https://two", 95.3, True, None), NO_AUDIO)
CUT = replace(
    LOADING,
    error=Message("devices.silent", {"name": "C920"}, "C920 is silent."),
    repeat=True,
    anchor=Anchor(0, 95.3),
    load_sent=True,
)
RETRYING = QueueState((Q1,), retrying=TWO, retries=1)
NEXT = Resolve("mock:one", lane="deck.load")


@mark.parametrize("similar,status", ((False, "loading"), (True, "paused")))
def test_with_repeat_on_a_retry_that_finds_no_sound_starts_the_song_over(
    similar: bool, status: str
) -> None:
    deck = replace(CUT, track=Track(TWO, "Two", similar=similar), status=status)
    start = State().put(RETRYING).put(deck)
    over = start.put(replace(deck, anchor=Anchor(0, 0.0), load_sent=False))
    again = Resolve(TWO, lane="deck.load", similar=similar)
    assert deck_failed(start, SILENT) == Outcome(over, effects=(again,), events=MOVED)


@mark.parametrize(
    "deck,retrying,reason,effect",
    (
        (replace(CUT, anchor=Anchor(0, 0.0)), TWO, NO_AUDIO, NEXT),
        (replace(CUT, repeat=False), TWO, NO_AUDIO, NEXT),
        (CUT, None, NO_AUDIO, *STOPPED),
        (CUT, TWO, "ffmpeg did not exit with code 0: 8", NEXT),
    ),
)
def test_a_song_silent_from_0_off_repeat_not_retried_or_refused_never_starts_over(
    deck: PlaybackState, retrying: str | None, reason: str, effect: Effect
) -> None:
    start = State().put(replace(RETRYING, retrying=retrying)).put(deck)
    assert deck_failed(start, replace(SILENT, reason=reason)).effects == (effect,)
