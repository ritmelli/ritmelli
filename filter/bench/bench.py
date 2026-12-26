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


class RawArea:
    """The raw voice area of that name, open as an instance of the filter opens it. `at`
    is where its memory is, None when the area stayed closed."""

    def __init__(self, name: str, access: str) -> None:
        self._made = ctypes.c_void_p()
        area = ctypes.c_void_p()
        made = ctypes.byref(self._made)
        dll().bench_raw_open(name, access, ctypes.byref(area), made)
        self.at = area.value

    def close(self, owner: int) -> None:
        """Close it, once, as the instance that writes with this `owner`."""
        dll().bench_raw_close(self._made, owner)


def write_raw(
    at: int | None, voice: NDArray[np.float32], owner: int, now: int, *about: int
) -> None:
    """Give the raw voice area at that address one block of the microphone, a row per
    frame. `about` is the voice permission, the hash of the microphone and its rate."""
    block = voice.ctypes, *voice.shape
    beat = ctypes.c_int64(now)
    dll().bench_raw_write(ctypes.c_void_p(at), *block, owner, beat, *about)
