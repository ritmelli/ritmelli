import math
from collections import OrderedDict
from collections.abc import Callable
from itertools import pairwise
from threading import Lock

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.messages import RATE
from ritmelli.audio.tuning import (
    WAVE_CACHE,
    WAVE_FLOOR_DB,
    WAVE_HIGH_HZ,
    WAVE_LOW_HZ,
    WAVE_MID_HZ,
    WAVE_STEP_S,
    WAVE_TOP_HZ,
)

type Done = Callable[[NDArray[np.uint8] | None, str], None]


class NoWaveform(LookupError):
    """No waveform of the track is kept: a refusal, not a failure."""


def columns(sound: NDArray[np.float32], rate: int) -> NDArray[np.uint8]:
    size = round(rate * WAVE_STEP_S)
    count = len(sound) // size
    window = np.hanning(size).astype(np.float32)
    hz = np.fft.rfftfreq(size, 1 / rate)
    edges = pairwise((WAVE_LOW_HZ, WAVE_MID_HZ, WAVE_HIGH_HZ, WAVE_TOP_HZ))
    bands = [(hz >= low) & (hz < high) for low, high in edges]
    scale = 2 / (size * (window * window).sum())
    second = round(1 / WAVE_STEP_S)
    found = np.zeros((count, len(bands)), np.uint8)
    for start in range(0, count, second):
        piece = sound[start * size : min(count, start + second) * size]
        rows = piece.reshape(len(piece) // size, size)
        power = np.abs(np.fft.rfft(rows * window)) ** 2
        for band, inside in enumerate(bands):
            db = 10 * np.log10(power[:, inside].sum(axis=1) * scale + 1e-12)
            byte = (db - WAVE_FLOOR_DB) / -WAVE_FLOOR_DB * 255
            found[start : start + len(power), band] = np.clip(byte, 0, 255)
    return found


class Accumulator:
    def __init__(
        self, seconds: float, write: Callable[[int, NDArray[np.uint8]], None]
    ) -> None:
        self._start = seconds
        self._write = write
        self._pending = [np.array([], np.float32)]

    def add(self, block: NDArray[np.float32]) -> None:
        self._pending.append(block.mean(axis=1))
        if sum(map(len, self._pending)) >= RATE:
            self.flush()

    def flush(self) -> None:
        sound = np.concatenate(self._pending)
        size = round(RATE * WAVE_STEP_S)
        first = math.ceil(self._start / WAVE_STEP_S - 1e-6)
        skip = round((first * WAVE_STEP_S - self._start) * RATE)
        count = max(0, (len(sound) - skip) // size)
        if count:
            self._write(first, columns(sound[skip : skip + count * size], RATE))
        self._pending = [sound[skip + count * size :]]
        self._start = (first + count) * WAVE_STEP_S


class Waveforms:
    def __init__(self) -> None:
        self._kept: OrderedDict[str, NDArray[np.uint8]] = OrderedDict()
        self._whole = set[str]()
        self._lock = Lock()

    def get(self, key: str) -> NDArray[np.uint8] | None:
        with self._lock:
            return self._kept.get(key)

    def count(self) -> int:
        return len(self._kept)

    def whole(self, key: str) -> bool:
        with self._lock:
            return key in self._whole

    def finish(self, key: str, wave: NDArray[np.uint8] | None = None) -> None:
        with self._lock:
            if wave is not None:
                self._store(key, wave)
            if key in self._kept:
                self._whole.add(key)

    def write(self, key: str, first: int, found: NDArray[np.uint8]) -> None:
        with self._lock:
            if key in self._whole:
                return
            kept = self._kept.get(key)
            end = first + len(found)
            wave = np.zeros((end if kept is None else max(end, len(kept)), 3), np.uint8)
            if kept is not None:
                wave[: len(kept)] = kept
            wave[first:end] = found
            self._store(key, wave)

    def _store(self, key: str, wave: NDArray[np.uint8]) -> None:
        self._kept[key] = wave
        self._kept.move_to_end(key)
        if len(self._kept) > WAVE_CACHE:
            old, _ = self._kept.popitem(last=False)
            self._whole.discard(old)
