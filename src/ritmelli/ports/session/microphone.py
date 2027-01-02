"""The raw voice, as the messages of the audio link of a session. The raw microphone
says what may leave."""

from collections.abc import Callable
from typing import Protocol

from ritmelli.audio.raw_voice.gate import Blocked, RawBlock
from ritmelli.kernel import Constant
from ritmelli.ports.session.frames import PART, To24k, pcm_frame, time_frame

VOICE_RATE = 24_000
TIME_EVERY_S = Constant(
    0.05,
    "s",
    why="The server wants the clock at least every 0.1 s. Half leaves room for a late"
    " turn.",
)
AHEAD_S = Constant(
    2.0, "s", why="The server closes a link whose index is further ahead of its clock."
)


class RawVoice(Protocol):
    """The raw microphone. The generation goes up each time `blocked` ends. An
    `allow(False)` drops what waits here and starts a new generation, also with an
    `allow(True)` right after it: without that, no voice would come back after a PART.
    What nobody took in 1 s is gone, since a message holds about 1.3 s of sound."""

    @property
    def blocked(self) -> Blocked | None: ...
    def allow(self, on: bool) -> None: ...
    def take(self) -> tuple[RawBlock, ...]: ...
    def close(self) -> None: ...


class Microphone:
    """What one audio link sends. The index counts samples from the first `due`, which
    the link asks once it is open, and never goes back."""

    def __init__(self, mic: RawVoice, now: Callable[[], float]) -> None:
        self._mic = mic
        self._now = now
        self._began: float | None = None
        self._turn: float | None = None
        self._generation = self._ended = None
        self._spoke = False
        self._index = 0
        self._owed = 0
        self._to24k = To24k()

    def owe_part(self) -> None:
        """Call it after the `allow(False)`, each time the server turns the microphone
        off: it drops the voice until it reads one PART for each, also when none was
        due."""
        self._owed += 1

    def part(self) -> bytes:
        """Ends the generation: nothing of it leaves after this."""
        self._ended, self._spoke = self._generation, False
        return PART

    def due(self) -> bytes:
        """The PART, the voice and the clock due now, or nothing, for one message. The
        microphone may shut in its own thread while the frames are written: when it is
        still shut after the last one, none of them leaves."""
        now = self._now()
        if self._began is None:
            self._began = now
        clock = round((now - self._began) * VOICE_RATE)
        blocks = self._mic.take()
        newest = blocks[-1].generation if blocks else self._generation
        message = voice = b""
        if self._owed or newest != self._generation:
            parts = max(self._owed, self._spoke)
            message = self.part() * parts
            self._generation, self._owed = newest, 0
        spoke, index = self._spoke, self._index
        for block in blocks:
            if block.generation == newest != self._ended:
                voice += self._said(block, clock)
        if self._mic.blocked is not None:
            voice, self._index = self.part() * spoke, index
        message += voice
        if not self._spoke:
            self._index = max(self._index, clock)
        turn = clock // (TIME_EVERY_S * VOICE_RATE)
        if turn != self._turn:
            self._turn = turn
            message += time_frame(self._index)
        return message

    def _said(self, block: RawBlock, clock: int) -> bytes:
        if not self._to24k.follows(block):
            self._index = max(self._index, clock)
        message = b""
        for samples in self._to24k(block):
            end = self._index + len(samples)
            if end <= clock + AHEAD_S * VOICE_RATE:
                message += pcm_frame(self._index, samples)
                self._index = end
                self._spoke = True
        return message
