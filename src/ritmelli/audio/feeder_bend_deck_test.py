import threading
import tracemalloc
from collections.abc import Sequence
from functools import partial
from time import sleep
from typing import override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck, Offer
from ritmelli.audio.core.deck_test import block, value
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.audio.feeder_bend_test import CURVE, SECONDS, read_to_its_end, take
from ritmelli.audio.feeder_keep_test import Polls, drained, ended
from ritmelli.audio.feeder_test import Tape, feeding, music, opener


class Offered(Deck):
    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self.made, self.told = threading.Event(), threading.Event()
        self.told.set()

    @override
    def offer(
        self,
        on_deck: int,
        blocks: Sequence[NDArray[np.float32]],
        seconds: Sequence[float],
    ) -> Offer:
        made = super().offer(on_deck, blocks, seconds)
        self.made.set()
        return made

    @override
    def answer(self, offer: Offer) -> bool | None:
        self.told.wait(1)
        return super().answer(offer)


def bending(
    feeder: Feeder,
    first: int,
    blocks: Sequence[NDArray[np.float32]] = CURVE,
    seconds: Sequence[float] = SECONDS,
) -> tuple[threading.Thread, list[bool]]:
    bent: list[bool] = []

    def bend() -> None:
        bent.append(feeder.bend(1, first, blocks, seconds))

    thread = threading.Thread(target=bend, daemon=True)
    thread.start()
    return thread, bent


def sounds(deck: Deck, played: list[float]) -> None:
    while not deck.ended:
        taken = value(deck)
        if taken is not None:
            played.append(taken)
        sleep(0)


@pytest.mark.parametrize(
    ("first", "blocks", "seconds", "bent_end"),
    [
        (1, CURVE[2:], SECONDS[2:], [22]),
        (3, CURVE[:2] * 2 + CURVE, SECONDS[:2] * 2 + SECONDS, [*[20, 21] * 3, 22]),
    ],
)
def test_a_bend_on_a_deck_that_holds_the_end_of_the_read_plays_to_the_bent_end(
    monkeypatch: pytest.MonkeyPatch,
    first: int,
    blocks: list[NDArray[np.float32]],
    seconds: list[float],
    bent_end: list[float],
) -> None:
    polls, deck, played = Polls(monkeypatch), Offered(4), list[float]()
    deck.switch(1, 0.0)
    feeder = Feeder(deck, opener(Tape(music(*range(4))[:-100], None)), 4, 4, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        feeder.keep(1)
        assert polls.until(partial(ended, feeder)) and polls.passed(2)
        deck.told.clear()
        thread, bent = bending(feeder, first, blocks, seconds)
        assert deck.made.wait(1)
        early = drained(deck, played)
        assert polls.passed(2)
        deck.told.set()
        assert polls.until(partial(drained, deck, played))
        thread.join()
    assert (early, bent, played) == (False, [True], [*range(first), *bent_end])
    assert deck.seconds == pytest.approx(0.705)


def test_a_bend_waits_while_the_deck_takes_nothing_and_a_halt_refuses_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck = Polls(monkeypatch), Offered(2)
    with read_to_its_end(polls, deck) as feeder:
        heard = [take(deck, polls), take(deck, polls)]
        assert polls.passed(2)
        thread, bent = bending(feeder, 2)
        assert deck.made.wait(1) and polls.passed(5)
        waited = [*bent]
        feeder.halt()
        thread.join()
        rest = [value(deck) for _ in range(3)]
    assert (waited, bent) == ([], [False])
    assert ([each[0] for each in heard], rest) == ([0, 1], [2, 3, None])


def test_a_bend_from_a_taken_block_is_refused_and_the_track_plays_to_its_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck, played = Polls(monkeypatch), Offered(2), list[float]()
    with read_to_its_end(polls, deck) as feeder:
        heard = [take(deck, polls)]
        assert polls.passed(2)
        thread, bent = bending(feeder, 0)
        assert deck.made.wait(1)
        heard.append(take(deck, polls))
        thread.join()
        assert polls.until(partial(drained, deck, played))
    assert (bent, [each[0] for each in heard], played) == (
        [False],
        [0, 1],
        [*range(2, 8)],
    )
    assert deck.seconds == pytest.approx(0.08)


def test_a_bend_racing_the_takes_of_the_sound_plays_each_block_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck, played = Polls(monkeypatch), Deck(4), list[float]()
    deck.switch(1, 0.0)
    feeder = Feeder(deck, opener(Tape(music(*range(40)), None)), 4, 4, {})
    curve = [block(100.0 + n) for n in range(8)]
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        feeder.keep(1)
        sound = threading.Thread(target=sounds, args=(deck, played), daemon=True)
        sound.start()
        assert polls.until(partial(ended, feeder))
        first = min(len(played) + 2, 36)
        bent = feeder.bend(1, first, curve, [n / 10 for n in range(8)])
        sound.join()
    old = list(range(40))
    assert played == ([*old[:first], *range(100, 108)] if bent else old)


def test_the_take_that_answers_an_offer_copies_it_into_the_ring_with_no_array() -> None:
    deck = Deck(4)
    deck.switch(1, 0.0)
    assert all(deck.put(1, block(n)) for n in range(4))
    early = [value(deck) for _ in range(3)]
    assert all(deck.put(1, block(n)) for n in range(4, 7))
    bent = [block(20.0), block(21.0), block(22.0), block(23.0)[:100]]
    offer = deck.offer(4, bent, [0.5, 0.6, 0.7, 0.8])
    tracemalloc.start()
    try:
        taken = deck.take()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    answer = deck.answer(offer)
    rest = [value(deck) for _ in range(2)]
    last = deck.take()
    again = deck.answer(offer)
    assert taken is not None and float(taken[0, 0]) == 20.0
    assert peak < block(0.0).nbytes
    assert (early, answer, again) == ([0.0, 1.0, 2.0], True, True)
    assert rest == [21.0, 22.0]
    assert last is not None and (last[:100] == 23.0).all() and not last[100:].any()
