import threading
from collections import deque
from functools import partial
from typing import override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import value
from ritmelli.audio.feeder import Decoder, Feed, Feeder
from ritmelli.audio.feeder_bend_test import CURVE, SECONDS
from ritmelli.audio.feeder_cue_test import next_track
from ritmelli.audio.feeder_keep_test import Polls, drained, ended
from ritmelli.audio.feeder_test import Frozen, Tape, Waits, feeding, music, opener
from ritmelli.audio.messages import BLOCK, CHANNELS, RATE
from ritmelli.audio.run_transition_race_test import Contended

INSIDE = 2 * BLOCK + 37


def numbered(frames: int) -> NDArray[np.float32]:
    return np.repeat(np.arange(frames, dtype=np.float32)[:, None], CHANNELS, axis=1)


def heard(deck: Deck, taken: list[NDArray[np.float32]]) -> bool:
    while (block := deck.take()) is not None:
        taken.append(block[:, 0].copy())
    return deck.ended


def from_inside(frames: int) -> list[float]:
    return [*range(INSIDE, frames), *[0.0] * (-(frames - INSIDE) % BLOCK)]


def test_a_block_read_before_the_switch_plays(monkeypatch: pytest.MonkeyPatch) -> None:
    deck = Deck(2)
    waits = Waits(monkeypatch)
    tape = Tape(music(1.0), None)
    feeder = Feeder(deck, opener(tape), 2, 2, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert waits.began.wait(1)
        deck.switch(1, 0.0)
        assert tape.closed.wait(1)
    played = deck.take()
    assert played is not None and (played == 1.0).all()
    assert deck.ended and deck.seconds == 0.01


def test_a_new_ask_while_the_decoder_opens_closes_it_unread() -> None:
    deck = Deck(2)
    opening, opened = threading.Event(), threading.Event()
    first, second = Frozen(), Tape(music(2.0), None)
    streams: list[str] = []

    def open_decoder(stream: str, seconds: float) -> Decoder:
        streams.append(stream)
        if stream == "c.webm":
            return second
        opening.set()
        opened.wait(1)
        return first

    feeder = Feeder(deck, open_decoder, 2, 2, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert opening.wait(1)
        feeder.ask(Feed(2, "b.webm", 0.0, False, False))
        feeder.ask(Feed(3, "c.webm", 0.0, False, False))
        deck.switch(3, 0.0)
        opened.set()
        assert second.closed.wait(1)
    assert streams == ["a.webm", "c.webm"]


def test_a_halt_after_the_track_ended_closes_nothing() -> None:
    deck = Deck(2)
    deck.switch(1, 0.0)
    tape = Tape(music(1.0), None)
    feeder = Feeder(deck, opener(tape), 2, 2, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert tape.closed.wait(1)
    tape.closed.clear()
    before = set(threading.enumerate())
    feeder.halt()
    for thread in set(threading.enumerate()) - before:
        thread.join(1)
    assert not tape.closed.is_set()


def test_a_bend_that_counts_the_list_while_the_read_ends_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, lock, deck = Polls(monkeypatch), Contended(), Deck(2)
    bender, counted, played = threading.get_ident(), threading.Event(), list[float]()

    class Overtaken(deque[NDArray[np.float32]]):
        @override
        def __len__(self) -> int:
            size = super().__len__()
            if threading.get_ident() == bender and not counted.is_set():
                counted.set()
                assert value(deck) == 0.0
                assert lock.until("waits")
            return size

    monkeypatch.setattr("ritmelli.audio.feeder.Lock", lambda: lock)
    monkeypatch.setattr("ritmelli.audio.feeder.deque", Overtaken)
    deck.switch(1, 0.0)
    feeder = Feeder(deck, opener(Tape(music(0.0, 1.0, 2.0), None)), 2, 2, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert polls.began.wait(1)
        bent = feeder.bend(1, 2, CURVE, SECONDS)
        assert polls.until(partial(drained, deck, played))
    assert (bent, played) == (False, [1.0, 2.0])


def test_a_cue_inside_a_block_plays_on_from_that_frame_and_keeps_the_seconds_true(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck, taken = Polls(monkeypatch), Deck(4), list[NDArray[np.float32]]()
    feeder = Feeder(deck, opener(Tape(numbered(12 * BLOCK + 100), None)), 4, 4, {})
    with feeding(feeder):
        feeder.prepare(Feed(1, "b.webm", 10.0, False, False), 6)
        assert polls.began.wait(1)
        feeder.cue(1, 10 + INSIDE / RATE)
        deck.switch(1, 10 + INSIDE / RATE)
        assert polls.until(lambda: deck.space() == 0)
        feeder.keep(1)
        assert polls.until(lambda: feeder.kept() is not None)
        assert polls.until(partial(heard, deck, taken))
        kept = feeder.kept()
    assert kept is not None and {b.dtype for b in kept.blocks} == {np.dtype(np.float32)}
    at = kept.seconds * RATE + kept.first * BLOCK
    assert (at, kept.blocks[0][0, 0]) == pytest.approx((10 * RATE + INSIDE, INSIDE))
    assert np.concatenate(taken).tolist() == from_inside(12 * BLOCK + 100)


def test_a_cue_inside_a_block_of_a_track_read_to_its_end_plays_to_its_last_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck, taken = Polls(monkeypatch), Deck(8), list[NDArray[np.float32]]()
    feeder = Feeder(deck, opener(Tape(numbered(5 * BLOCK + 100), None)), 8, 8, {})
    with feeding(feeder):
        feeder.prepare(next_track(), 10)
        assert polls.until(partial(ended, feeder))
        feeder.cue(1, INSIDE / RATE)
        deck.switch(1, INSIDE / RATE)
        assert polls.until(partial(heard, deck, taken))
        feeder.keep(1)
        assert polls.until(partial(ended, feeder))
    assert np.concatenate(taken).tolist() == from_inside(5 * BLOCK + 100)
