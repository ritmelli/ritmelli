"""The filter bench: the real `filter/apo/micfx.cpp`, which a test runs block by block
with no audio service. `build.ps1` builds the DLL this module loads."""

import ctypes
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


class Bench:
    """An instance of the filter, open on the ring of that name, as Windows makes one
    for each program that opens a microphone. With None for `microphone`, its GUID, the
    instance does not know which one it is on."""

    def __init__(
        self, ring: str, microphone: str | None, rate: int = RATE, channels: int = 1
    ) -> None:
        self._handle = ctypes.c_void_p()
        made = ctypes.byref(self._handle)
        dll().bench_make(ring, ctypes.c_float(rate), channels, rate, microphone, made)

    def block(
        self, voice: NDArray[np.float32], silent: bool = False
    ) -> tuple[NDArray[np.float32], bool]:
        """What the game gets for one block of the microphone, a row per frame and at
        most a second of them, and whether the filter marked it as silence."""
        heard = np.full_like(voice, np.nan)
        marked = dll().bench_block(
            self._handle, voice.ctypes, heard.ctypes, len(voice), silent
        )
        return heard, bool(marked)

    def unlock(self) -> None:
        """Close the microphone. The instance leaves the ring and stays alive."""
        dll().bench_unlock(self._handle)

    def lock(self) -> None:
        """Open it again, with the same instance."""
        dll().bench_lock(self._handle)

    def close(self) -> None:
        dll().bench_free(self._handle)
