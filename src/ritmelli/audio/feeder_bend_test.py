import math
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from functools import partial
from typing import override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import block, value
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.audio.feeder_keep_test import Polls, drained, ended, plain
from ritmelli.audio.feeder_test import Tape, feeding, music, opener
from ritmelli.audio.loudness_level_test import Stalls
from ritmelli.audio.run_transition_race_test import Contended

CURVE = [block(20.0), block(21.0), block(22.0)[:240]]
SECONDS = [0.5, 0.6, 0.7]


class Raced(Deck):
    def __init__(self, meanwhile: Callable[[], None]) -> None:
        super().__init__(2)
        self._meanwhile = meanwhile

    @override
    def put(
        self, generation: int, block: NDArray[np.float32], at: float = math.nan
    ) -> bool:
        if block[0, 0] == 4.0:
            self._meanwhile()
        return super().put(generation, block, at)


@contextmanager
def read_to_its_end(polls: Polls, deck: Deck) -> Generator[Feeder]:
    deck.switch(1, 0.0)
    feeder = Feeder(deck, opener(Tape(music(*range(8)), None)), 2, 2, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        feeder.keep(1)
        assert polls.until(partial(ended, feeder))
        yield feeder


def take(deck: Deck, polls: Polls) -> tuple[float | None, float]:
    assert polls.passed(2)
    return value(deck), deck.seconds


def test_a_bend_past_the_deck_plays_its_blocks_at_their_seconds_to_the_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck = Polls(monkeypatch), Deck(2)
    with read_to_its_end(polls, deck) as feeder:
        bent = feeder.bend(1, 3, CURVE, SECONDS)
        kept = feeder.kept()
        heard = [take(deck, polls) for _ in range(6)]
    blocks = [0, 1, 2, 20, 21, 22]
    assert kept is not None and (bent, kept.bent) == (True, (3, SECONDS))
    assert (plain(kept), deck.ended) == ((1, 0.0, 0, blocks, True, None), True)
    assert [each[0] for each in heard] == blocks
    seconds = [each[1] for each in heard]
    assert seconds == pytest.approx([0.01, 0.02, 0.03, 0.51, 0.61, 0.705])


def test_a_second_bend_keeps_the_seconds_of_the_first_before_its_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck = Polls(monkeypatch), Deck(2)
    with read_to_its_end(polls, deck) as feeder:
        again, last = [block(30.0), block(31.0)], [block(40.0)]
        bent = [
            feeder.bend(1, 4, CURVE, SECONDS),
            feeder.bend(1, 3, again, [0.9, 1.0]),
            feeder.bend(1, 4, last, [1.2]),
        ]
        heard = [take(deck, polls) for _ in range(5)]
    assert bent == [True, True, True]
    assert [each[0] for each in heard] == [0, 1, 2, 30, 40]
    seconds = [each[1] for each in heard]
    assert seconds == pytest.approx([0.01, 0.02, 0.03, 0.91, 1.21])


def test_a_bend_from_the_block_after_the_deck_needs_no_kept_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck, played = Polls(monkeypatch), Deck(2), list[float]()
    with read_to_its_end(polls, deck) as feeder:
        feeder.forget()
        assert polls.passed(2)
        bent = feeder.bend(1, 2, CURVE, SECONDS)
        assert polls.until(partial(drained, deck, played))
    assert (bent, played) == (True, [0, 1, 20, 21, 22])


def test_a_bend_with_no_track_read_or_of_another_generation_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck, played = Polls(monkeypatch), Deck(2), list[float]()
    idle = Feeder(Deck(2), opener(), 2, 2, {}).bend(1, 0, CURVE, SECONDS)
    with read_to_its_end(polls, deck) as feeder:
        other = feeder.bend(2, 2, CURVE, SECONDS)
        assert polls.until(partial(drained, deck, played))
    assert (idle, other, played) == (False, False, list(range(8)))


def test_a_bend_before_the_read_of_the_track_ends_is_refused() -> None:
    deck = Deck(2)
    deck.switch(1, 0.0)
    stalls = Stalls(music(*range(8)))
    feeder = Feeder(deck, opener(stalls), 2, 2, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        feeder.keep(1)
        assert stalls.reading.wait(1)
        bent = feeder.bend(1, 4, CURVE, SECONDS)
        kept = plain(feeder.kept())
        feeder.halt()
        assert stalls.closed.wait(1)
    assert (bent, kept) == (False, (1, 0.0, 0, list(range(8)), False, None))


def test_a_bend_from_the_block_the_feeder_puts_waits_for_that_put(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, lock, bent = Polls(monkeypatch), Contended(), list[bool]()
    monkeypatch.setattr("ritmelli.audio.feeder.Lock", lambda: lock)

    def bend() -> None:
        bent.append(feeder.bend(1, 4, CURVE, SECONDS))
        lock.step("bent")

    def meanwhile() -> None:
        threading.Thread(target=bend).start()
        lock.until("waits", "bent")

    deck, played = Raced(meanwhile), list[float]()
    with read_to_its_end(polls, deck) as feeder:
        assert polls.until(lambda: drained(deck, played) and bool(bent))
    old = list(range(8))
    assert played == ([*old[:4], 20, 21, 22] if bent == [True] else old)
