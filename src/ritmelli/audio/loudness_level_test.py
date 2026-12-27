import threading
from collections import deque
from typing import override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.meters import Levels
from ritmelli.audio.core.mixer import Mixer
from ritmelli.audio.core.mixer_test import TUNING
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.feeder import Feed, Feeder
from ritmelli.audio.feeder_test import Frozen, Tape, feeding, opener
from ritmelli.audio.loudness.meter_test import tone
from ritmelli.audio.messages import (
    AudioCommand,
    AudioEvent,
    Ended,
    Load,
    Measured,
    Started,
    Starved,
)


class Measures(Deck):
    def __init__(self, capacity: int) -> None:
        super().__init__(capacity)
        self.capacity = capacity
        self.measures: list[tuple[int, float, float, bool]] = []
        self.whole = threading.Event()

    @override
    def measured(
        self, generation: int, lufs: float, gain_db: float, whole: bool
    ) -> None:
        super().measured(generation, lufs, gain_db, whole)
        self.measures.append((self.capacity - self.space(), lufs, gain_db, whole))
        if whole:
            self.whole.set()


class Stalls(Frozen):
    def __init__(self, audio: NDArray[np.float32]) -> None:
        super().__init__()
        self.left = np.split(audio, len(audio) // 480)

    @override
    def read(self, frames: int) -> NDArray[np.float32] | None:
        return self.left.pop(0) if self.left else super().read(frames)


def fed(deck: Measures, decoder: Tape, feed: Feed) -> None:
    deck.switch(feed.generation, feed.seconds)
    feeder = Feeder(deck, opener(decoder), 3100, 3100, {})
    feeder.ask(feed)
    feeder.run(lambda: not decoder.closed.is_set())


def test_a_read_from_second_0_guesses_at_8_and_30_s_and_is_whole_at_its_end() -> None:
    deck = Measures(3100)
    fed(deck, Tape(tone(31.0, 0.5), None), Feed(1, "https://a", 0.0, True, False))
    measures = [
        (n, round(gain + lufs, 9), whole) for n, lufs, gain, whole in deck.measures
    ]
    assert measures == [(800, -11.0, False), (3000, -11.0, False), (3100, -11.0, True)]


@pytest.mark.parametrize(
    ("seconds", "audio", "error", "kept"),
    [(10.0, 31.0, None, [800, 3000]), (0.0, 1.0, RuntimeError("exit code 1"), [100])],
)
def test_a_read_from_another_second_or_one_that_fails_only_guesses(
    seconds: float, audio: float, error: Exception | None, kept: list[int]
) -> None:
    deck = Measures(3100)
    fed(
        deck, Tape(tone(audio, 0.01), error), Feed(1, "https://a", seconds, True, False)
    )
    assert [(n, gain, whole) for n, _, gain, whole in deck.measures] == [
        (n, 9.0, False) for n in kept
    ]


def test_a_read_that_does_not_measure_is_silent_or_halts_marks_nothing() -> None:
    deck = Measures(3100)
    fed(deck, Tape(tone(1.0, 0.5), None), Feed(1, "https://a", 0.0, False, False))
    deck.switch(2, 0.0)
    stalls = Stalls(tone(1.0, 0.5))
    feeder = Feeder(deck, opener(stalls), 3100, 3100, {})
    with feeding(feeder):
        feeder.ask(Feed(2, "https://b", 0.0, True, False))
        assert stalls.reading.wait(1)
        feeder.halt()
        assert stalls.closed.wait(1)
    fed(deck, Tape(tone(1.0, 0.0), None), Feed(3, "https://c", 0.0, True, False))
    assert deck.measures == []


def test_a_new_reading_starts_at_the_last_measure_of_its_track(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deck = Measures(3100)
    tapes = [
        Tape(tone(1.0, 0.5), None),
        *(Tape(tone(9.0, 0.01), None) for _ in range(5)),
    ]
    feeder = Feeder(deck, opener(*tapes), 3100, 3100, {})
    reads = [
        ("https://a", 0.0, "youtube:a"),
        ("https://a?again", 0.0, "youtube:a"),
        ("https://a", 2.0, "youtube:a"),
        ("https://b", 2.0, None),
        ("https://c", 0.0, None),
        ("https://b", 0.0, None),
    ]
    aimed: list[bool] = []

    def ask() -> None:
        stream, seconds, tag = reads[len(aimed)]
        generation = len(aimed) + 1
        deck.switch(generation, seconds)
        feeder.ask(Feed(generation, stream, seconds, True, False, tag))

    def read_and_polled(_: float) -> None:
        assert tapes[len(aimed)].closed.is_set()
        aimed.append(deck.measure is not None)
        if len(aimed) < len(reads):
            ask()

    monkeypatch.setattr("ritmelli.audio.feeder.sleep", read_and_polled)
    ask()
    feeder.run(lambda: len(aimed) < len(reads))
    whole_db = deck.measures[0][2]
    assert aimed == [True] * len(reads)
    assert [(n, gain, whole) for n, _, gain, whole in deck.measures] == [
        (100, whole_db, True),
        (0, whole_db, True),
        (0, whole_db, True),
        (800, 9.0, False),
        (900, 9.0, False),
        (800, 9.0, False),
        (900, 9.0, True),
        (0, 9.0, False),
        (800, 9.0, False),
        (900, 9.0, True),
    ]


class EndsAsItIsTaken(Deck):
    ending = False

    @override
    def take(self) -> NDArray[np.float32] | None:
        if self.ending:
            self.measured(2, -8.5, -2.5, True)
            self.end(2, 480)
        return super().take()


def test_a_measure_goes_out_once_and_a_whole_one_before_its_end() -> None:
    deck, outbox = EndsAsItIsTaken(2), deque[AudioEvent]()
    inbox = deque[AudioCommand]([Load(token=7, deck=0, generation=2, seconds=0.0)])
    mixer = Mixer([deck], Splice(0), Levels(0.5), inbox, outbox, {}, *TUNING)
    mixer.render()
    assert deck.put(2, np.zeros((480, 2), np.float32))
    mixer.render()
    deck.measured(2, -8.0, -3.0, False)
    mixer.render()
    mixer.render()
    deck.measured(1, -20.0, 9.0, True)
    mixer.render()
    deck.ending = True
    mixer.render()
    assert list(outbox) == [
        Started(token=7, frame=480, seconds=0.0),
        Measured(token=7, lufs=-8.0, whole=False),
        Starved(token=7, frame=960),
        Measured(token=7, lufs=-8.5, whole=True),
        Ended(token=7, frame=2400, seconds=0.01),
    ]
