from dataclasses import replace

from pytest import mark

from ritmelli.audio.effects import AdoptDeck, PauseDeck, SeekDeck
from ritmelli.features.library.state import LibraryState
from ritmelli.features.playback.state import Anchor, Track
from ritmelli.features.queue.on_deck_failed_repeat_test import CUT, NEXT, RETRYING
from ritmelli.features.queue.on_deck_failed_test import RUNNING, TWO
from ritmelli.features.queue.on_resolve_failed import resolve_failed
from ritmelli.features.queue.state import QueueState, Waiting
from ritmelli.kernel import Effect, Outcome, State
from ritmelli.ports.clock.effects import Wait
from ritmelli.sources.effects import Resolve, ResolveFailed

LOOKUP = Resolve(TWO, lane="deck.load")
REFUSED = ResolveFailed(LOOKUP, "Sign in to confirm")
ASKED = replace(CUT, load_sent=False)


@mark.parametrize(
    "asked,left,pause",
    (("loading", "playing", ()), ("paused", "paused", (PauseDeck(),))),
)
def test_with_repeat_on_a_refused_lookup_plays_the_dropped_stream_from_0(
    asked: str, left: str, pause: tuple[Effect, ...]
) -> None:
    deck = replace(ASKED, status=asked)
    start = State().put(LibraryState(downloads=(RUNNING,))).put(RETRYING).put(deck)
    over = replace(deck, status=left, anchor=Anchor(0, 0.0), starting=False)
    assert resolve_failed(start, REFUSED) == Outcome(
        start.put(QueueState(RETRYING.items)).put(over),
        effects=(AdoptDeck(lane="deck.load"), SeekDeck(0.0), *pause),
    )


@mark.parametrize(
    "waiting,failed,effect",
    (
        (Waiting(Track(TWO, "Two"), 95.3), REFUSED, NEXT),
        (None, replace(REFUSED, reason="timed out"), Wait(2.0, lane="deck.load")),
        (None, replace(REFUSED, of=replace(LOOKUP, stream_error="403")), NEXT),
    ),
)
def test_a_lookup_after_a_wait_offline_or_of_a_backup_never_plays_the_stream_again(
    waiting: Waiting | None, failed: ResolveFailed, effect: Effect
) -> None:
    start = State().put(replace(RETRYING, waiting=waiting)).put(ASKED)
    assert resolve_failed(start, failed).effects == (effect,)
