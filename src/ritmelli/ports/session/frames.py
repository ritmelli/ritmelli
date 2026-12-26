"""The raw voice as the server of a session reads it: at 24 kHz, in whole frames
of 20 ms."""

import struct

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.core.voice import To48k
from ritmelli.audio.messages import RATE
from ritmelli.audio.raw_voice.gate import RawBlock
from ritmelli.kernel import Constant

FRAME = 480
ROOM = Constant(
    RATE + 1,
    "samples at 48 kHz",
    why="What a block of one second needs. At some rates the division by the rate gives"
    " a hair over 48000, which counts as one more sample. With no room for it, `To48k`"
    " drops the oldest one.",
)
CUTOFF = Constant(
    10500,
    "Hz",
    why="Above nearly all of speech, and the low-pass is halfway down there. What is"
    " still loud past 12 kHz folds back into the voice as a hiss.",
)
TAPS = Constant(
    61,
    "samples at 48 kHz",
    why="With 41, a sound at 12 kHz is only 29 dB lower, and with these, 58 dB. They"
    " delay the voice by less than a millisecond.",
)


def low_pass() -> NDArray[np.float64]:
    at = np.arange(TAPS) - (TAPS - 1) / 2
    weights = np.sinc(2 * CUTOFF / RATE * at) * np.hamming(TAPS)
    return weights / weights.sum()


LOW_PASS = low_pass()


class To24k:
    """The raw voice with no gap between its blocks. What is left of one waits here for
    the next, and after a cut none of it comes out."""

    def __init__(self) -> None:
        self._next: tuple[int, int] | None = None
        self._to48k = To48k(int(ROOM))
        self._left = np.zeros(len(LOW_PASS) - 2)

    def follows(self, block: RawBlock) -> bool:
        return self._next == (block.generation, block.start)

    def __call__(self, block: RawBlock) -> NDArray[np.int16]:
        """One row for each frame. A block has at most one second, and may be empty."""
        if not self.follows(block):
            self.__init__()
        self._next = block.generation, block.start + len(block.pcm)
        at48k = self._to48k((block.pcm,), block.rate) if len(block.pcm) else block.pcm
        sound = np.concatenate((self._left, at48k))
        voice = np.convolve(sound, LOW_PASS, "valid")[::2]
        frames = len(voice) // FRAME
        self._left = sound[2 * frames * FRAME :]
        whole = np.rint(voice[: frames * FRAME] * 32768)
        return np.clip(whole, -32768, 32767).astype(np.int16).reshape(frames, FRAME)


def framed(tag: bytes, body: bytes) -> bytes:
    return struct.pack("<4sI", tag, len(body)) + body


PART = framed(b"PART", struct.pack("<H", 0))


def pcm_frame(index: int, samples: NDArray[np.int16]) -> bytes:
    return framed(b"PCM ", struct.pack("<Hq", 0, index) + samples.tobytes())


def time_frame(index: int) -> bytes:
    return framed(b"TIME", struct.pack("<q", index))
