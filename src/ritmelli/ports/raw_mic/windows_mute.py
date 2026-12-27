import math
from collections.abc import Callable
from time import perf_counter
from typing import NamedTuple

from ritmelli import diagnostics
from ritmelli.audio.raw_voice.gate import Blocked
from ritmelli.ports.raw_mic.tuning import MUTE_FRESH_S

ReadMute = Callable[[], bool | None]
TargetRead = tuple[int, ReadMute]


class Found(NamedTuple):
    target: int
    began: float
    shut: Blocked | None
    told: int


class WindowsMute:
    """Whether Windows lets the voice of a microphone leave. `mute_of` gives the read
    of its mute, or None for one that has none now: no voice leaves, and the next turn
    asks again. Only the thread that turns calls them, since a search or a read can
    hang, and only another thread calls `shut`."""

    _target = 0
    _last = Found(_target, -math.inf, None, 0)

    def __init__(self, mute_of: Callable[[int], ReadMute | None]) -> None:
        self._mute_of = mute_of
        self._shuts = self._seen = 0

    def shut(self, target: int) -> Blocked | None:
        """Why the voice of the target may not leave now, or None. A reason that a turn
        found shuts the next look, also when the next turn no longer finds it, unless
        that look is at no microphone, or at another one that was read since."""
        self._target, last, before = target, self._last, self._seen
        self._seen = max(before, last.told)
        if target == 0:
            return None
        if last.target != target:
            return "windows_mute"
        old = perf_counter() - last.began > MUTE_FRESH_S
        if last.shut is None and (old or last.told > before):
            return "windows_mute"
        return last.shut

    def read_once(self, held: TargetRead | None) -> TargetRead | None:
        """One turn: reads the mute of the target, with the read that the last one gave.
        When the microphone changes before the read begins, none begins, and `shut` sees
        nothing of the turn."""
        target, last = self._target, self._last
        if target == 0:
            return None
        read: ReadMute | None = None
        began, kept = -math.inf, None
        shut: Blocked | None = "windows_mute"
        try:
            read = held[1] if held and held[0] == target else self._mute_of(target)
            if self._target != target:
                return None
            if read is None:
                shut = "unknown_mic"
            else:
                began, muted = perf_counter(), read()
                kept = None if muted is None else (target, read)
                shut = None if muted is False else shut
        except Exception as error:
            diagnostics.fault(error, "hear")
            if read is None and self._target != target:
                return None
        self._shuts += shut is not None
        told = last.told if last.target == target else 0
        self._last = Found(target, began, shut, self._shuts if shut else told)
        return kept
