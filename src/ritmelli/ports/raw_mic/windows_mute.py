import math
from collections.abc import Callable
from threading import Event, Thread
from time import perf_counter_ns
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
    began_ns: float
    shut: Blocked | None
    told: int
    failed_ns: float


class WindowsMute:
    """Whether Windows lets the voice of a microphone leave. `mute_of` gives the read
    of its mute, or None for one that has none now: no voice leaves, and a later turn
    asks again. Only the worker calls them, since a search or a read can hang.
    Only the other thread calls `shut`."""

    _target = 0
    _last = Found(_target, -math.inf, None, 0, -math.inf)

    def __init__(self, mute_of: Callable[[int], ReadMute | None]) -> None:
        self.closed = Event()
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
        if last.shut is None and (
            (perf_counter_ns() - last.began_ns) * 1e-9 > MUTE_FRESH_S
            or last.told > before
        ):
            return "windows_mute"
        return last.shut

    def listen(self) -> Callable[[], None]:
        """Start one worker and return its close, which waits up to MUTE_HANG_S for a
        lookup or a read in progress, so the worker can release its reader."""
        hears = Thread(target=self.keep, daemon=True)
        hears.start()

        def close() -> None:
            self.closed.set()
            hears.join(MUTE_HANG_S)

        return close

    def keep(self) -> None:
        held: TargetRead | None = None
        while not self.closed.wait(MUTE_POLL_S):
            held = self.read_once(held)

    def _obsolete(self, target: int) -> bool:
        return self.closed.is_set() or self._target != target

    def read_once(self, held: TargetRead | None) -> TargetRead | None:
        """Reuse the reader for the same microphone. After a turn that gave none, look
        it up again only MUTE_SEARCH_S later. Discard a lookup if its target is no
        longer selected, or the worker was closed, when the read is due."""
        target, last = self._target, self._last
        if target == 0 or (
            last.target == target
            and (perf_counter_ns() - last.failed_ns) * 1e-9 < MUTE_SEARCH_S
        ):
            return None
        if self._obsolete(target):
            return None
        read: ReadMute | None = None
        began_ns, kept = -math.inf, None
        shut: Blocked | None = "windows_mute"
        try:
            read = held[1] if held and held[0] == target else self._mute_of(target)
            began_ns = perf_counter_ns()
            if self._obsolete(target):
                return None
            if read is None:
                shut = "unknown_mic"
            else:
                muted = read()
                kept = None if muted is None else (target, read)
                shut = None if muted is False else shut
        except Exception as error:
            diagnostics.fault(error, "hear")
            if read is None and self._obsolete(target):
                return None
        self._shuts += shut is not None
        told = self._shuts if shut else (last.told if last.target == target else 0)
        failed_ns = -math.inf if kept else perf_counter_ns()
        self._last = Found(target, began_ns, shut, told, failed_ns)
        return kept
