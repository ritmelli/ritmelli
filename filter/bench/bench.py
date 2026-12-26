"""The filter bench: the real `filter/apo/micfx.cpp`, which a test runs block by block
with no audio service. `build.ps1` builds the DLL this module loads."""

import ctypes
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from functools import cache
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.messages import RATE

BUILT = ContextVar("BUILT", default=Path(__file__).parent / "out" / "bench.dll")


def dll() -> ctypes.CDLL:
    """The build that `BUILT` names, one per context, so that two can take turns."""
    return loaded(BUILT.get())


@cache
def loaded(path: Path) -> ctypes.CDLL:
    built = ctypes.CDLL(str(path))
    built.bench_make.restype = ctypes.HRESULT
    built.bench_lock.restype = ctypes.HRESULT
    built.bench_voice_only.restype = ctypes.HRESULT
    return built


def clock(ms: int) -> None:
    """Hold the clock of every filter at `ms`. -1 gives the real one back."""
    dll().bench_clock(ctypes.c_int64(ms))


def meanwhile(first: Callable[[], object], second: Callable[[], object]) -> None:
    """Run `first`, and `second` in the middle of it: right after the filter takes its
    place in the ring, as when two programs open a microphone at once."""
    step = ctypes.CFUNCTYPE(None)(second)
    dll().bench_meanwhile(step)
    first()


class Bench:
    """An instance of the filter, open on the ring of that name, as Windows makes one
    for each program that opens a microphone. With None for `microphone`, its GUID, the
    instance does not know which one it is on. With `host`, it is the host, with a fake
    vendor effect inside that turns each sample whose size is under 0.25 into zero.
    It makes its raw voice area, named `area`, with that `access` or the real one."""

    def __init__(
        self,
        ring: str,
        microphone: str | None,
        rate: int = RATE,
        channels: int = 1,
        host: bool = False,
        access: str | None = None,
    ) -> None:
        self.ring, self.area = ring, f"{ring}Area"
        self._rate = rate
        self._handle = ctypes.c_void_p()
        made = ctypes.byref(self._handle)
        hz = ctypes.c_float(rate)
        area = self.area, access
        dll().bench_make(ring, hz, channels, rate, microphone, host, *area, made)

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

    def voice_only(self, on: bool) -> None:
        """Leave the voice effect and the music to the host, as the filter does on a
        microphone that has one, or take them back. A host raises."""
        dll().bench_voice_only(self._instance(), on)

    def answers(self, interface: str) -> bool:
        """Whether Windows gets the interface of that IID from the instance."""
        return bool(dll().bench_answers(self._instance(), interface))

    def clsid(self) -> str:
        """The CLSID under which the instance says it is registered."""
        given = ctypes.create_string_buffer(16)
        dll().bench_clsid(self._instance(), given)
        return f"{{{uuid.UUID(bytes_le=given.raw)}}}".upper()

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

    def drop(self) -> None:
        """Free the instance with its microphone still open."""
        dll().bench_drop(self._instance())
        self._handle.value = None

    def _instance(self) -> ctypes.c_void_p:
        if not self._handle:
            raise ValueError("close already freed this filter")
        return self._handle


class RawVoice:
    """An instance of the filter with that `owner` as its id, as the raw voice area sees
    one. It starts closed, or open at `at`, where the test has plain memory for it."""

    def __init__(self, owner: int, at: int | None = None) -> None:
        self._made = ctypes.c_void_p()
        made = ctypes.byref(self._made)
        dll().bench_raw_make(owner, ctypes.c_void_p(at), made)

    def write(
        self, voice: NDArray[np.float32], now: int, later: int, *about: int
    ) -> None:
        """Give it one block of the microphone, a row per frame. Its clock says `now` at
        the start of the block, and `later` when it looks again. `about` is the voice
        permission, the hash of the microphone and its rate."""
        block = voice.ctypes, *voice.shape
        readings = ctypes.c_int64(now), ctypes.c_int64(later)
        dll().bench_raw_write(self._made, *block, *readings, *about)

    def free(self, now: int) -> None:
        """What a block with a permission of 0 calls in place of `write`: give the place
        back, or only beat in the wait."""
        dll().bench_raw_free(self._made, ctypes.c_int64(now))

    def open(self, name: str, access: str) -> int | None:
        """Open the area of that name. Returns where its memory is, or None when the
        area stays closed."""
        area = ctypes.c_void_p()
        dll().bench_raw_open(self._made, name, access, ctypes.byref(area))
        return area.value

    def close(self, now: int) -> None:
        """Close the area. A second close does nothing."""
        dll().bench_raw_close(self._made, ctypes.c_int64(now))
