from typing import override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import value
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import BLOCK, RATE


@pytest.mark.parametrize(
    ("stream", "tail", "played"),
    [
        ("https://a", 168, []),
        (Growing("partial.webm"), 168, []),
        ("https://a", BLOCK + 168, [2.0, 3.0]),
        ("a.webm", 168, [2.0]),
    ],
)
def test_only_a_stream_fragment_after_the_deck_ran_dry_waits_for_the_retry(
    stream: str, tail: int, played: list[float]
) -> None:
    deck, heard = Deck(2), list[float | None]()
    deck.switch(1, 32.2)

    class Late(Tape):
        @override
        def read(self, frames: int) -> NDArray[np.float32] | None:
            if self.reading.is_set() and not heard:
                heard.extend([value(deck), value(deck)])
            return super().read(frames)

    tape = Late(music(1.0, 2.0, 3.0)[: BLOCK + tail], None)
    feeder = Feeder(deck, opener(tape), 2, 2, {})
    feeder.ask(Feed(1, stream, 32.2, False, False))
    feeder.run(lambda: not tape.closed.is_set())
    assert heard == [1.0, None]
    assert [value(deck) for _ in played] == played and deck.ended
    frames = BLOCK + tail if played else BLOCK
    assert deck.seconds == 32.2 + frames / RATE


def test_a_short_stream_can_start_on_a_deck_that_waited_for_its_first_block() -> None:
    deck = Deck(1)
    deck.switch(1, 0.0)
    assert deck.take() is None
    tape = Tape(music(1.0)[:168], None)
    feeder = Feeder(deck, opener(tape), 1, 1, {})
    feeder.ask(Feed(1, "https://a", 0.0, False, False))
    feeder.run(lambda: not tape.closed.is_set())
    assert value(deck) == 1.0 and deck.ended
    assert deck.seconds == 168 / RATE


def test_a_fragment_after_a_full_block_waiting_in_the_feeder_plays_with_it() -> None:
    deck, heard = Deck(2), list[float | None]()
    deck.switch(1, 0.0)

    class Waiting(Tape):
        @override
        def read(self, frames: int) -> NDArray[np.float32] | None:
            block = super().read(frames)
            if block is not None and len(block) < frames:
                heard.extend([value(deck), value(deck)])
            return block

    tape = Waiting(music(1.0, 2.0, 3.0)[: 2 * BLOCK + 168], None)
    feeder = Feeder(deck, opener(tape), 2, 1, {})
    feeder.keep(1)
    feeder.ask(Feed(1, "https://a", 0.0, False, False))
    feeder.run(lambda: not tape.closed.is_set())
    assert heard == [1.0, None]
    assert [value(deck), value(deck)] == [2.0, 3.0]
    assert deck.ended and deck.seconds == (2 * BLOCK + 168) / RATE
