import math
from collections.abc import Sequence
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.messages import BLOCK, CHANNELS, RATE


class Measure(NamedTuple):
    generation: int
    lufs: float
    gain_db: float
    whole: bool


class Offer(NamedTuple):
    first: int
    blocks: NDArray[np.float32]
    seconds: NDArray[np.float64]


def _wrapped[T: np.generic](ring: NDArray[T], start: int, values: NDArray[T]) -> None:
    split = len(ring) - start
    ring[start : start + len(values)] = values[:split]
    ring[: max(len(values) - split, 0)] = values[split:]


class Deck:
    def __init__(self, capacity: int) -> None:
        self._capacity = capacity
        self._blocks = np.zeros((capacity + 1, BLOCK, CHANNELS), np.float32)
        self._tags = np.zeros(len(self._blocks), np.int64)
        self._from_zero = np.zeros(len(self._blocks), np.bool_)
        self._at = np.full(len(self._blocks), math.nan)
        self._head = 0
        self._tail = 0
        self._missed: int | None = None
        self._played = 0
        self._start = 0.0
        self.decoded: tuple[int | None, float | None] = (None, None)
        self._end: tuple[int, int] | None = None
        self._fail: tuple[int, str] | None = None
        self.cut_generation: int | None = None
        self._rewind: tuple[int, int] | None = None
        self._again: int | None = None
        self._measure: Measure | None = None
        self._offer: Offer | None = None
        self._answered: Offer | None = None
        self._accepted = False
        self.generation = 0

    def space(self) -> int:
        return self._capacity - (self._head - self._tail)

    def put(
        self, generation: int, block: NDArray[np.float32], at: float = math.nan
    ) -> bool:
        if generation != self.generation or self.space() == 0:
            return False
        slot = self._head % len(self._tags)
        frames = len(block)
        self._blocks[slot, :frames] = block
        self._blocks[slot, frames:] = 0.0
        self._tags[slot] = generation
        self._from_zero[slot] = self._again == generation
        self._at[slot] = at
        if self._from_zero[slot]:
            self.decoded = None, None
        self._again = None
        self._head += 1
        return True

    def end(self, generation: int, frames: int) -> None:
        self._end = (generation, frames)

    def fail(self, generation: int, reason: str) -> None:
        self._fail = (generation, reason)

    def again(self, generation: int) -> None:
        self._again = generation

    def clear_end(self) -> bool:
        end = self._end
        if end is None or end is not self._rewind:
            return False
        self._end = None
        return True

    def measured(
        self, generation: int, lufs: float, gain_db: float, whole: bool
    ) -> None:
        self._measure = Measure(generation, lufs, gain_db, whole)

    def switch(self, generation: int, seconds: float) -> None:
        self._tail = self._head
        self._played = 0
        self._start = seconds
        self.generation = generation

    def pending(self, generation: int) -> list[NDArray[np.float32]]:
        slots = len(self._tags)
        return [
            self._blocks[n % slots].copy()
            for n in range(self._tail, self._head)
            if self._tags[n % slots] == generation
        ]

    def rewind(self) -> None:
        self._rewind = self._end

    def offer(
        self,
        on_deck: int,
        blocks: Sequence[NDArray[np.float32]],
        seconds: Sequence[float],
    ) -> Offer:
        padded = np.zeros((len(blocks), BLOCK, CHANNELS), np.float32)
        for index, bent in enumerate(blocks):
            padded[index, : len(bent)] = bent
        first = self._head - on_deck
        offer = self._offer = Offer(first, padded, np.array(seconds))
        return offer

    def answer(self, offer: Offer) -> bool | None:
        return self._accepted if self._answered is offer else None

    def withdraw(self) -> None:
        self._offer = None

    def peek(self) -> NDArray[np.float32] | None:
        slot = self._next()
        return None if slot is None else self._blocks[slot]

    def take(self) -> NDArray[np.float32] | None:
        slot = self._next()
        if slot is None:
            self._missed = self._tail
            return None
        if self._from_zero[slot]:
            self._start = 0.0
            self._played = 0
        at = float(self._at[slot])
        if not math.isnan(at):
            self._start = at - self._played / RATE
        self._tail += 1
        self._played += BLOCK
        return self._blocks[slot]

    def _next(self) -> int | None:
        slots = len(self._tags)
        self.weigh_offer()
        head = self._head
        if self._tail < head and self._tags[self._tail % slots] != self.generation:
            self._tail += 1
        return None if self._tail == head else self._tail % slots

    def weigh_offer(self) -> None:
        offer = self._offer
        if offer is not self._answered:
            self._accepted = offer is not None and self._swap(offer)
            self._answered = offer

    def _swap(self, offer: Offer) -> bool:
        start = offer.first % len(self._tags)
        if self._tail > offer.first or self._tags[start] != self.generation:
            return False
        _wrapped(self._blocks, start, offer.blocks)
        _wrapped(self._at, start, offer.seconds)
        self._head = offer.first + len(offer.blocks)
        self._end = None
        return True

    @property
    def seconds(self) -> float:
        generation, end = self.decoded
        current = generation == self.generation
        if current and end is not None and self._tail == self._head:
            return end
        frames = self._end_frames()
        played = self._played if frames is None else min(self._played, frames)
        return self._start + played / RATE

    @property
    def starved(self) -> bool:
        return self._missed == self._head

    @property
    def ended(self) -> bool:
        return self._end_frames() is not None and self._tail == self._head

    @property
    def failed(self) -> str | None:
        fail = self._fail
        return fail[1] if fail is not None and fail[0] == self.generation else None

    @property
    def measure(self) -> Measure | None:
        measure = self._measure
        return measure if measure and measure.generation == self.generation else None

    def _end_frames(self) -> int | None:
        end = self._end
        return end[1] if end is not None and end[0] == self.generation else None
