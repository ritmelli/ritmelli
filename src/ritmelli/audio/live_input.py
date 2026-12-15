from collections.abc import Callable
from time import monotonic

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.messages import RATE
from ritmelli.audio.tuning import LIVE_STALE_S

MAGIC = int.from_bytes(b"RLIV", "little")
VERSION = 1
FRAMES = 2 * RATE
LAYOUT = np.dtype(
    [
        ("magic", "<u4"),
        ("version", "<u4"),
        ("rate", "<u4"),
        ("frames", "<u4"),
        ("written", "<i8"),
        ("read", "<i8"),
        ("beat", "<u8"),
        ("data", "<f4", FRAMES),
    ]
)
SIZE = LAYOUT.itemsize


class LiveInput:
    def __init__(self, memory: NDArray[np.uint8]) -> None:
        ring = self._ring = memory.view(LAYOUT)[0]
        header = ring["magic"], ring["version"], ring["rate"], ring["frames"]
        if header != (MAGIC, VERSION, RATE, FRAMES):
            raise ValueError(
                f"live input has magic {header[0]:#x}, version {header[1]},"
                f" rate {header[2]} and {header[3]} frames"
            )
        self._beat = ring["beat"]
        self._last = monotonic()

    def take(self, frames: int) -> NDArray[np.float32]:
        ring = self._ring
        block = np.zeros(frames, np.float32)
        written, beat = int(ring["written"]), ring["beat"]
        now = monotonic()
        if beat != self._beat:
            self._beat, self._last = beat, now
        if now - self._last >= LIVE_STALE_S:
            ring["read"] = written
        else:
            read = int(ring["read"])
            count = min(frames, written - read)
            start = read % FRAMES
            first = min(count, FRAMES - start)
            data = ring["data"]
            block[:first] = data[start : start + first]
            block[first:count] = data[: count - first]
            ring["read"] = read + count
        return block


OpenLive = Callable[[], tuple[LiveInput, Callable[[], None]] | None]
