"""The filter bench: the real `filter/apo/micfx.cpp`, which a test runs block by block
with no audio service. `build.ps1` builds the DLL this module loads."""

import ctypes
from collections.abc import Callable
from functools import cache
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.messages import RATE


@cache
def dll() -> ctypes.CDLL:
    built = ctypes.CDLL(str(Path(__file__).parent / "out" / "bench.dll"))
    built.bench_make.restype = ctypes.HRESULT
    built.bench_lock.restype = ctypes.HRESULT
    return built


def clock(ms: int) -> None:
    """Hold the clock of every filter at `ms`. -1 gives the real one back."""
    dll().bench_clock(ctypes.c_int64(ms))


def meanwhile(first: Callable[[], None], second: Callable[[], None]) -> None:
    """Run `first`, and `second` in the middle of it: right after the filter takes its
    place in the ring, as when two programs open a microphone at once."""
    step = ctypes.CFUNCTYPE(None)(second)
    dll().bench_meanwhile(step)
    first()


class Bench:
    """An instance of the filter, open on the ring of that name, as Windows makes one
    for each program that opens a microphone. With None for `microphone`, its GUID, the
    instance does not know which one it is on."""

    def __init__(
        self, ring: str, microphone: str | None, rate: int = RATE, channels: int = 1
    ) -> None:
        self._rate = rate
        self._handle = ctypes.c_void_p()
        made = ctypes.byref(self._handle)
        dll().bench_make(ring, ctypes.c_float(rate), channels, rate, microphone, made)

    def block(
        self, voice: NDArray[np.float32], silent: bool = False
    ) -> tuple[list[object], bool]:
        """What the game gets for one block of the microphone, a row per frame and at
        most a second of them: the frames the filter says are valid, NaN where it wrote
        nothing, and whether it marked them as silence."""
        heard = np.full((self._rate, *voice.shape[1:]), np.nan, np.float32)
        frames = ctypes.c_uint(len(voice))
        marked = dll().bench_block(
            self._instance(), voice.ctypes, heard.ctypes, ctypes.byref(frames), silent
        )
        return heard[: frames.value].tolist(), bool(marked)

    def unlock(self) -> None:
        """Close the microphone. The instance leaves the ring and stays alive."""
        dll().bench_unlock(self._instance())

    def lock(self) -> None:
        """Open it again, with the same instance."""
        dll().bench_lock(self._instance())

    def close(self) -> None:
        """Free the instance. A second close does nothing, and any other call raises."""
        if self._handle:
            dll().bench_free(self._handle)
            self._handle.value = None

    def _instance(self) -> ctypes.c_void_p:
        if not self._handle:
            raise ValueError("close already freed this filter")
        return self._handle
