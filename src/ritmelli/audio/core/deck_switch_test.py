from typing import cast

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.messages import BLOCK, CHANNELS


class SwitchedMidCopy:
    def __init__(self, deck: Deck) -> None:
        self._deck = deck

    def __len__(self) -> int:
        return BLOCK

    def __array__(self, dtype: object) -> NDArray[np.float32]:
        self._deck.switch(2, 0.0)
        return np.full((BLOCK, CHANNELS), 1.0, np.float32)


def late_put(deck: Deck) -> bool:
    return deck.put(1, cast(NDArray[np.float32], SwitchedMidCopy(deck)))


class PublishedWhileTheHeadIsRead(Deck):
    publishing = False

    def __getattribute__(self, name: str) -> object:
        value = super().__getattribute__(name)
        if name == "_head" and self.publishing:
            self.publishing = False
            late_put(self)
        return value


class WeighedWhileTheEndIsRead(Deck):
    def __getattribute__(self, name: str) -> object:
        value = super().__getattribute__(name)
        if name == "_end":
            self.weigh_offer()
        return value


def test_a_block_published_after_the_switch_never_plays() -> None:
    deck = Deck(3)
    deck.switch(1, 0.0)
    assert late_put(deck)
    assert deck.put(2, np.full((BLOCK, CHANNELS), 2.0, np.float32))
    deck.offer(2, [np.full((BLOCK, CHANNELS), 0.5, np.float32)] * 2, [0.0, 0.0])
    deck.weigh_offer()
    first = deck.take()
    assert first is not None and float(first[0, 0]) == 2.0 and deck.take() is None


def test_a_look_skips_a_block_of_the_older_track_and_leaves_the_next_to_take() -> None:
    deck = Deck(3)
    deck.switch(1, 0.0)
    assert late_put(deck) and deck.peek() is None
    assert deck.put(2, np.full((BLOCK, CHANNELS), 2.0, np.float32))
    looked, taken = deck.peek(), deck.take()
    assert looked is not None and taken is not None
    assert (float(looked[0, 0]), float(taken[0, 0])) == (2.0, 2.0)


def test_a_block_published_while_the_take_reads_the_head_never_plays() -> None:
    deck = PublishedWhileTheHeadIsRead(2)
    deck.switch(1, 0.0)
    deck.publishing = True
    assert deck.take() is None


def test_an_offer_accepted_while_the_end_is_read_does_not_repeat_the_track() -> None:
    deck = WeighedWhileTheEndIsRead(1)
    deck.switch(1, 0.0)
    assert deck.put(1, np.full((BLOCK, CHANNELS), 1.0, np.float32))
    deck.end(1, BLOCK)
    deck.offer(1, [np.full((BLOCK, CHANNELS), 0.5, np.float32)], [0.0])
    assert not deck.clear_end()


def test_a_deck_of_one_block_takes_the_new_generation_after_that_take() -> None:
    deck = Deck(1)
    deck.switch(1, 0.0)
    assert late_put(deck)
    assert not deck.put(2, np.full((BLOCK, CHANNELS), 2.0, np.float32))
    assert deck.take() is None
    assert deck.put(2, np.full((BLOCK, CHANNELS), 2.0, np.float32))
    first = deck.take()
    assert first is not None and float(first[0, 0]) == 2.0 and deck.take() is None


def test_an_end_or_a_fail_of_the_older_generation_leaves_the_new_one() -> None:
    deck = Deck(1)
    deck.switch(2, 0.0)
    assert deck.failed is None
    deck.end(1, BLOCK)
    deck.fail(1, "the decoder died")
    assert not deck.ended and deck.failed is None
    deck.fail(2, "the decoder died")
    assert deck.failed == "the decoder died"
