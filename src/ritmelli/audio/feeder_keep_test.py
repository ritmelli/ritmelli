import threading
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from functools import partial
from typing import override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.deck_test import value
from ritmelli.audio.feeder import Feed, Feeder, Kept
from ritmelli.audio.feeder_test import Tape, Waits, feeding, music, opener
from ritmelli.audio.loudness.meter_test import tone
from ritmelli.audio.loudness_level_test import Stalls
from ritmelli.audio.tuning import AHEAD, STREAM_AHEAD


class Polls(Waits):
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__(monkeypatch)
        self.changed = threading.Condition()

    @override
    def __call__(self, seconds: float) -> None:
        super().__call__(seconds)
        with self.changed:
            self.changed.notify_all()

    def until(self, ready: Callable[[], bool]) -> bool:
        with self.changed:
            return self.changed.wait_for(ready, 1)

    def passed(self, polls: int) -> bool:
        seen = len(self.seconds)
        return self.until(lambda: len(self.seconds) >= seen + polls)


def values(blocks: Sequence[NDArray[np.float32]]) -> list[float]:
    return [float(each[0, 0]) for each in blocks]


def plain(kept: Kept | None) -> tuple[object, ...]:
    assert kept is not None
    return (*kept[:3], values(kept.blocks), kept.ended, kept.lufs)


def ended(feeder: Feeder) -> bool:
    kept = feeder.kept()
    return kept is not None and kept.ended


def drained(deck: Deck, played: list[float]) -> bool:
    while (taken := value(deck)) is not None:
        played.append(taken)
    return deck.ended


@contextmanager
def read_to_its_end() -> Generator[tuple[Deck, Feeder]]:
    deck = Deck(4)
    deck.switch(1, 0.0)
    tape = Tape(music(1.0, 2.0, 3.0), None)
    feeder = Feeder(deck, opener(tape), 4, 4, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 0.0, False, False))
        assert tape.closed.wait(1)
        yield deck, feeder


def test_a_keep_reads_to_the_end_ahead_of_the_deck_which_gets_the_same_blocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls, deck, played = Polls(monkeypatch), Deck(2), list[float]()
    deck.switch(1, 3.0)
    tape = Tape(music(*range(12)), None)
    feeder = Feeder(deck, opener(tape), 2, 2, {})
    with feeding(feeder):
        feeder.ask(Feed(1, "a.webm", 3.0, False, False))
        assert polls.began.wait(1)
        feeder.keep(1)
        assert polls.until(partial(ended, feeder))
        assert polls.until(partial(drained, deck, played))
        kept = plain(feeder.kept())
    assert feeder.kept() is None
    assert kept == (1, 3.0, 0, list(range(12)), True, None)
    assert played == list(range(12))


def test_the_list_starts_at_the_next_block_the_deck_plays_with_30_s_of_a_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deck, played = Deck(int(STREAM_AHEAD)), list[float | None]()
    kept = list[tuple[object, ...]]()

    class ReadOut(Stalls):
        @override
        def read(self, frames: int) -> NDArray[np.float32] | None:
            if not self.left:
                snapshot = plain(feeder.kept())
                feeder.halt()
                kept.append(snapshot)
            return super().read(frames)

    def full(_: float) -> None:
        played.extend(value(deck) for _ in range(5))
        feeder.keep(1)

    monkeypatch.setattr("ritmelli.audio.feeder.sleep", full)
    deck.switch(1, 0.0)
    stalls = ReadOut(music(*range(3010)))
    feeder = Feeder(deck, opener(stalls), int(AHEAD), int(STREAM_AHEAD), {})
    feeder.ask(Feed(1, "https://a", 0.0, False, False))
    feeder.run(lambda: not stalls.let_go.is_set())
    assert played == [0.0, 1.0, 2.0, 3.0, 4.0]
    assert kept == [(1, 0.0, 5, list(range(5, 3010)), False, None)]


def test_a_keep_after_the_end_of_the_file_is_whole_at_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls = Polls(monkeypatch)
    with read_to_its_end() as (deck, feeder):
        assert value(deck) == 1.0
        feeder.keep(1)
        assert polls.until(partial(ended, feeder))
        kept = plain(feeder.kept())
    assert kept == (1, 0.0, 1, [2.0, 3.0], True, None)


def test_a_second_keep_of_the_same_generation_gives_the_same_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls = Polls(monkeypatch)
    with read_to_its_end() as (deck, feeder):
        feeder.keep(1)
        assert polls.until(partial(ended, feeder))
        first = feeder.kept()
        assert value(deck) == 1.0
        feeder.keep(1)
        assert polls.passed(2)
        again = feeder.kept()
    assert first is not None and again is not None and first.blocks is not again.blocks
    assert plain(again) == (1, 0.0, 0, [1.0, 2.0, 3.0], True, None)


def test_a_forget_lets_go_of_the_list_and_a_new_keep_starts_at_the_deck(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    polls = Polls(monkeypatch)
    with read_to_its_end() as (deck, feeder):
        feeder.keep(1)
        assert polls.until(partial(ended, feeder))
        assert value(deck) == 1.0
        feeder.forget()
        gone = feeder.kept()
        assert polls.passed(2)
        feeder.keep(1)
        assert polls.until(partial(ended, feeder))
        kept = plain(feeder.kept())
    assert gone is None
    assert kept == (1, 0.0, 1, [2.0, 3.0], True, None)


def test_an_error_in_a_keep_ends_the_list_with_what_it_read_and_its_lufs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deck, found = Deck(25), list[Kept | None]()
    deck.switch(1, 0.0)
    audio = tone(1.0, 0.5)
    feeder = Feeder(deck, opener(Tape(audio, RuntimeError("exit code 1"))), 25, 25, {})

    def full(_: float) -> None:
        found.append(feeder.kept())

    monkeypatch.setattr("ritmelli.audio.feeder.sleep", full)
    feeder.ask(Feed(1, "https://a", 0.0, True, False))
    feeder.keep(1)
    feeder.run(lambda: not found)
    [kept] = found
    assert kept is not None and kept.ended
    assert kept.lufs == pytest.approx(-6.0206, abs=0.001)
    assert kept.first == 0
    np.testing.assert_array_equal(np.concatenate(kept.blocks), audio, strict=True)
