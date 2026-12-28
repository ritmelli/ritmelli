from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import block, value


def test_only_a_missed_take_starves_the_deck_until_the_next_put() -> None:
    deck = Deck(1)
    deck.switch(1, 0.0)
    assert deck.peek() is None and not deck.starved
    assert deck.take() is None and deck.starved
    assert deck.put(1, block(1.0)) and not deck.starved
    assert value(deck) == 1.0 and not deck.starved


def test_the_blocks_not_taken_come_in_order_and_none_after_the_last() -> None:
    deck = Deck(3)
    deck.switch(1, 0.0)
    assert all(deck.put(1, block(v)) for v in (1.0, 2.0, 3.0))
    assert value(deck) == 1.0
    assert [float(b[0, 0]) for b in deck.pending(1)] == [2.0, 3.0]
    assert [value(deck), value(deck)] == [2.0, 3.0]
    assert deck.pending(1) == []


def test_the_blocks_are_copies_that_a_later_put_leaves_as_they_were() -> None:
    deck = Deck(1)
    deck.switch(1, 0.0)
    assert deck.put(1, block(1.0))
    pending = deck.pending(1)
    for later in (2.0, 3.0):
        assert value(deck) is not None and deck.put(1, block(later))
    assert value(deck) == 3.0 and float(pending[0][0, 0]) == 1.0


def test_a_block_of_another_generation_does_not_come() -> None:
    deck = Deck(2)
    deck.switch(1, 0.0)
    assert deck.put(1, block(1.0))
    assert (len(deck.pending(1)), deck.pending(2)) == (1, [])
