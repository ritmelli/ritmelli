import math
from collections.abc import Callable
from threading import Event, Thread
from time import perf_counter
from typing import NamedTuple

from ritmelli import diagnostics
from ritmelli.audio.raw_voice.gate import Blocked
from ritmelli.ports.raw_mic.tuning import (
    MUTE_FRESH_S,
    MUTE_HANG_S,
    MUTE_POLL_S,
    MUTE_SEARCH_S,
)

ReadMute = Callable[[], bool | None]
TargetRead = tuple[int, ReadMute]


class Found(NamedTuple):
    target: int
    began: float
    shut: Blocked | None
    told: int
    again: float


class WindowsMute:
    """Whether Windows lets the voice of a microphone leave. `mute_of` gives the read
    of its mute, or None for one that has none now: no voice leaves, and a turn asks
    again MUTE_SEARCH_S later. Only the thread of `keep` calls them, since a read can
    hang, and only another thread calls `shut`."""

    _target = 0
    _last = Found(_target, -math.inf, None, 0, -math.inf)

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

    def listen(self) -> Callable[[], None]:
        """Starts the thread, and gives what closes it. What a read left registered in
        Windows goes only when its thread ends, so the close waits for a slow answer.
        MUTE_HANG_S is for a read that never answers."""
        closed = Event()
        hears = Thread(None, self.keep, "hear", (closed,), daemon=True)
        hears.start()

        def close() -> None:
            closed.set()
            hears.join(MUTE_HANG_S)

        return close

    def keep(self, closed: Event) -> None:
        held: TargetRead | None = None
        while not closed.wait(MUTE_POLL_S):
            held = self.turn(held)

    def turn(self, held: TargetRead | None) -> TargetRead | None:
        """Reads the mute of the target, with the read that the last turn gave. After a
        turn that gave none, the ones that come before `again` do nothing, unless the
        microphone changed."""
        target, began, kept = self._target, -math.inf, None
        same = self._last.target == target
        if target == 0 or (same and perf_counter() < self._last.again):
            return None
        shut: Blocked | None = "windows_mute"
        try:
            if held is None or held[0] != target:
                read = self._mute_of(target)
            else:
                read = held[1]
            if read is None:
                shut = "unknown_mic"
            else:
                began, muted = perf_counter(), read()
                kept = None if muted is None else (target, read)
                shut = None if muted is False else shut
        except Exception as error:
            diagnostics.fault(error, "hear")
        self._shuts += shut is not None
        told = self._last.told if same else 0
        told = told if shut is None else self._shuts
        again = -math.inf if kept else perf_counter() + MUTE_SEARCH_S
        self._last = Found(target, began, shut, told, again)
        return kept
