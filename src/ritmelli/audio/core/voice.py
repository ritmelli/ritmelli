import math

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.messages import RATE


class To48k:
    def __init__(self, frames: int) -> None:
        self._steps = np.arange(frames, dtype=np.float64)
        self._at = np.zeros(frames, np.float64)
        self._index = np.zeros(frames, np.int64)
        self._low = np.zeros(frames, np.float32)
        self._high = np.zeros(frames, np.float32)
        self._out = np.zeros(frames, np.float32)
        self._rate: int | None = None
        self._last = 0.0
        self._phase = 0.0

    def __call__(
        self, views: tuple[NDArray[np.float32], ...], rate: int
    ) -> NDArray[np.float32]:
        if rate != self._rate:
            self._rate, self._last, self._phase = rate, float(views[0][0]), 0.0
        step = rate / RATE
        frames = sum(len(view) for view in views)
        over = math.ceil((frames - self._phase) / step) - len(self._out)
        self._phase += max(over, 0) * step
        done = 0
        for view in views:
            done += self._chunk(view, step, done)
        return self._out[:done]

    def _chunk(self, view: NDArray[np.float32], step: float, done: int) -> int:
        wanted = math.ceil((len(view) - self._phase) / step)
        count = min(max(wanted, 0), len(self._out) - done)
        at = self._at[:count]
        np.multiply(self._steps[:count], step, out=at)
        np.add(at, self._phase, out=at)
        first = int(np.searchsorted(at, 1.0))
        index = self._index[:count]
        np.floor(at, out=index, casting="unsafe")
        np.subtract(at, index, out=at)
        high = np.take(view, index, out=self._high[:count], mode="clip")
        np.subtract(index, 1, out=index)
        low = np.take(view, index, out=self._low[:count], mode="clip")
        low[:first] = self._last
        np.subtract(high, low, out=high)
        np.multiply(high, at, out=high)
        np.add(low, high, out=self._out[done : done + count])
        self._phase = max(self._phase + (count * step - len(view)), 0.0)
        self._last = float(view[-1])
        return count
