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
    ("stream", "blocks", "miss_after", "played"),
    [
        ("https://a", 1, 1, []),
        (Growing("partial.webm"), 1, 1, []),
        ("a.webm", 1, 1, [2.0]),
        ("https://a", 0, 0, [1.0]),
        ("https://a", 2, 1, [2.0, 3.0]),
        ("https://a", 2, 2, [2.0, 3.0]),
    ],
)
def test_only_an_isolated_stream_fragment_after_a_missed_read_stays_silent(
    stream: str, blocks: int, miss_after: int, played: list[float]
) -> None:
    deck, heard = Deck(2), list[float | None]()
    deck.switch(1, 32.2)
    audio = music(1.0, 2.0, 3.0)[: blocks * BLOCK + 168]

    class Late(Tape):
        @override
        def read(self, frames: int) -> NDArray[np.float32] | None:
            if len(self._audio) == len(audio) - miss_after * BLOCK:
                heard.extend([value(deck), value(deck)])
            return super().read(frames)

    tape = Late(audio, None)
    feeder = Feeder(deck, opener(tape), 2, 1, {})
    feeder.keep(1)
    feeder.ask(Feed(1, stream, 32.2, False, False))
    feeder.run(lambda: not tape.closed.is_set())
    assert heard == ([1.0, None] if miss_after else [None, None])
    assert [value(deck) for _ in played] == played and deck.ended
    assert deck.seconds == 32.2 + (blocks * BLOCK + (168 if played else 0)) / RATE
