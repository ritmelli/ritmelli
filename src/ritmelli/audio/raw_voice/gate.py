import math
from collections import deque
from dataclasses import dataclass, field
from typing import Literal, NamedTuple, Protocol

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.raw_voice.tuning import (
    APP_FRESH_MS,
    LOOK_GAP_S,
    RAW_DISCARD_S,
    RAW_HOLD_S,
    VOICE_FRESH_MS,
)

Blocked = Literal[
    "no_filter",
    "closed",
    "app_stopped",
    "unknown_mic",
    "late",
    "windows_mute",
    "call_mute",
]


class RawBlock(NamedTuple):
    """A piece of the raw voice. The generation goes up each time the gate opens, and
    `start` counts the frames of its generation before this block: none is missing."""

    generation: int
    start: int
    rate: int
    pcm: NDArray[np.float32]


class Look(Protocol):
    """One look at the ring: what the app and the filter wrote there, and the sound that
    came since the look before."""

    @property
    def permission(self) -> int: ...

    @property
    def target(self) -> int: ...

    @property
    def app_ms(self) -> int: ...

    @property
    def voice_ms(self) -> int: ...

    @property
    def source(self) -> tuple[int, ...]: ...

    @property
    def stranger(self) -> bool: ...

    @property
    def whole(self) -> bool: ...

    @property
    def rate(self) -> int: ...

    @property
    def pcm(self) -> NDArray[np.float32]: ...


@dataclass
class Opening:
    origin: tuple[object, ...]
    since: float
    heard: int = 0
    frames: int = 0
    held: deque[tuple[float, RawBlock]] = field(
        default_factory=deque[tuple[float, RawBlock]]
    )


class Gate:
    """Says what may leave. `blocked` is why nothing may, or None while the voice may.

    `take` gets each look with its time, or None with no ring, and `shut`, a reason that
    is not in the ring, such as a mute of Windows. It gives the blocks held long enough.
    """

    def __init__(self) -> None:
        self.blocked: Blocked | None = "no_filter"
        self._generation = 0
        self._opening: Opening | None = None
        self._looked = -math.inf

    def take(
        self, now: float, look: Look | None, shut: Blocked | None
    ) -> tuple[RawBlock, ...]:
        before, self._looked = self._looked, now
        if look is None:
            return self._close("no_filter")
        blocked = refusal(look, shut, now - before > LOOK_GAP_S)
        if blocked is not None:
            return self._close(blocked)
        self.blocked = None
        origin = (look.permission, look.target, look.rate, look.source)
        opening = self._opening
        if opening is None or opening.origin != origin:
            self._generation += 1
            self._opening = Opening(origin, now)
            return ()
        waited = before - opening.since >= RAW_DISCARD_S
        if waited and opening.heard >= RAW_DISCARD_S * look.rate and len(look.pcm):
            block = RawBlock(self._generation, opening.frames, look.rate, look.pcm)
            opening.held.append((now, block))
            opening.frames += len(look.pcm)
        opening.heard += len(look.pcm)
        out: list[RawBlock] = []
        while opening.held and now - opening.held[0][0] >= RAW_HOLD_S:
            out.append(opening.held.popleft()[1])
        return tuple(out)

    def _close(self, blocked: Blocked) -> tuple[RawBlock, ...]:
        self.blocked, self._opening = blocked, None
        return ()


def refusal(look: Look, shut: Blocked | None, late: bool) -> Blocked | None:
    if shut is not None:
        return shut
    if look.permission == 0:
        return "closed"
    if look.app_ms > APP_FRESH_MS:
        return "app_stopped"
    if look.stranger:
        return "unknown_mic"
    if look.voice_ms > VOICE_FRESH_MS:
        return "no_filter"
    return "late" if late or not look.whole else None
