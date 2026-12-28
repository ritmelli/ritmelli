import threading
from collections.abc import Generator
from contextlib import contextmanager
from queue import SimpleQueue

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import value
from ritmelli.audio.feeder import Decoder, Feed, Feeder, OpenDecoder
from ritmelli.audio.messages import BLOCK, CHANNELS
from ritmelli.audio.tuning import AHEAD, STREAM_AHEAD


def music(*values: float) -> NDArray[np.float32]:
    each = np.repeat(np.array(values, np.float32), BLOCK * CHANNELS)
    return each.reshape(-1, CHANNELS)


class Tape:
    def __init__(self, audio: NDArray[np.float32], error: Exception | None) -> None:
        self._audio = audio
        self._error = error
        self.reading = threading.Event()
        self.closed = threading.Event()

    def read(self, frames: int) -> NDArray[np.float32] | None:
        self.reading.set()
        block, self._audio = self._audio[:frames], self._audio[frames:]
        if not len(block) and self._error:
            raise self._error
        return block if len(block) and not self.closed.is_set() else None

    def close(self) -> None:
        self.closed.set()


class Frozen:
    def __init__(self) -> None:
        self.reading = threading.Event()
        self.closed = threading.Event()
        self.let_go = threading.Event()

    def read(self, frames: int) -> NDArray[np.float32] | None:
        self.reading.set()
        self.closed.wait()
        return None

    def close(self) -> None:
        if self.closed.is_set():
            self.let_go.set()
        self.closed.set()


class Waits:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.seconds: list[float] = []
        self.began = threading.Event()
        monkeypatch.setattr("ritmelli.audio.feeder.sleep", self)

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)
        self.began.set()


def opener(*decoders: Decoder | Exception) -> OpenDecoder:
    left = list(decoders)

    def open_decoder(stream: str, seconds: float) -> Decoder:
        decoder = left.pop(0)
        if isinstance(decoder, Exception):
            raise decoder
        return decoder

    return open_decoder


@contextmanager
def feeding(feeder: Feeder) -> Generator[None]:
    going, left = threading.Event(), threading.Event()
    going.set()

    def run() -> None:
        feeder.run(going.is_set)
        left.set()

    threading.Thread(target=run, daemon=True).start()
    try:
        yield
    finally:
        going.clear()
    assert left.wait(1)


def test_the_blocks_reach_the_deck_in_order_and_then_the_end() -> None:
    deck = Deck(4)
    deck.switch(1, 0.0)
    tape = Tape(music(1.0, 2.0, 3.0), None)
    feeder = Feeder(deck, opener(tape), 4, 4, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert tape.closed.wait(1)
    assert [value(deck) for _ in range(4)] == [1.0, 2.0, 3.0, None]
    assert deck.ended


def test_a_new_ask_plays_the_new_track_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    deck = Deck(2)
    deck.switch(1, 0.0)
    old, new = Tape(music(1.0, 1.0, 1.0), None), Tape(music(5.0, 6.0), None)

    class Late(SimpleQueue[Feed]):
        def put(self, item: Feed, *args: object, **kwargs: object) -> None:
            super().put(item)
            assert (new if item.generation == 2 else old).reading.wait(1)

    monkeypatch.setattr("ritmelli.audio.feeder.SimpleQueue", Late)
    feeder = Feeder(deck, opener(old, new), 2, 2, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        feeder.ask(Feed(2, "b.webm", 0.0, False, False))
        deck.switch(2, 0.0)
        assert new.closed.wait(1)
    assert [value(deck), value(deck), value(deck)] == [5.0, 6.0, None]


def test_a_decoder_with_no_audio_fails_its_generation_and_says_why() -> None:
    deck = Deck(2)
    deck.end(0, 1)
    deck.rewind()
    empty, broken = Tape(music(), None), Tape(music(), RuntimeError("exit code 1"))
    feeder = Feeder(deck, opener(empty, broken), 2, 2, {})
    with feeding(feeder):
        deck.switch(1, 0.0)
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert empty.closed.wait(1)
        first = deck.failed
        deck.switch(2, 0.0)
        feeder.ask(Feed(2, "https://a", 0.0, False, False))
        assert broken.closed.wait(1)
        assert deck.decoded == (2, None)
    assert deck.clear_end()
    assert [first, deck.failed] == ["the decoder gave no audio", "exit code 1"]


def test_an_error_after_some_audio_ends_the_track_where_it_stopped() -> None:
    deck = Deck(4)
    deck.switch(1, 0.0)
    tape = Tape(music(1.0, 1.0)[:720], RuntimeError("exit code 1"))
    feeder = Feeder(deck, opener(tape), 4, 4, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert tape.closed.wait(1)
    assert [value(deck) for _ in range(3)] == [1.0, 1.0, None]
    assert deck.seconds == 0.015


def test_a_file_waits_with_200_blocks_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    deck = Deck(250)
    deck.switch(1, 0.0)
    waits = Waits(monkeypatch)
    feeder = Feeder(deck, opener(Tape(music(*range(201)), None)), int(AHEAD), 3000, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert waits.began.wait(1)
    assert (waits.seconds[0], 250 - deck.space()) == (0.01, 200)


def test_a_new_ask_frees_a_read_stuck_on_a_frozen_stream() -> None:
    deck = Deck(int(STREAM_AHEAD))
    deck.switch(1, 0.0)
    frozen, after = Frozen(), Tape(music(4.0), None)
    feeder = Feeder(deck, opener(frozen, after), int(AHEAD), int(STREAM_AHEAD), {})
    with feeding(feeder):
        feeder.ask(Feed(1, "https://a", 0.0, False, False))
        assert frozen.reading.wait(1)
        feeder.ask(Feed(2, "b.webm", 0.0, False, False))
        deck.switch(2, 0.0)
        assert after.closed.wait(1)
    assert [value(deck), value(deck)] == [4.0, None]
