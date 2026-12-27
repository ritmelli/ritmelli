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
    choice: tuple[int]
    again: float


class WindowsMute:
    """Whether Windows lets the voice of a microphone leave. `mute_of` gives the read
    of its mute, or None for one that has none now: no voice leaves, and a turn asks
    again MUTE_SEARCH_S later. Only the thread of `keep` calls them, since a search or a
    read can hang, and only another thread calls `shut`."""

    _target = 0
    _choice = (_target,)
    _last = Found(_target, -math.inf, None, 0, _choice, -math.inf)

    def __init__(self, mute_of: Callable[[int], ReadMute | None]) -> None:
        self._mute_of = mute_of
        self._shuts = self._seen = 0
        self._closed = Event()

    def shut(self, target: int) -> Blocked | None:
        """Why the voice of the target may not leave now, or None. A reason that a turn
        found shuts the next look, also when the next turn no longer finds it, unless
        that look is at no microphone, or at another one that was read since."""
        self._target, last, before = target, self._last, self._seen
        self._seen = max(before, last.told)
        if target == 0:
            return None
        if target != self._choice[0]:
            self._choice = (target,)
        if last.target != target:
            return "windows_mute"
        old = perf_counter() - last.began > MUTE_FRESH_S
        if last.shut is None and (old or last.told > before):
            return "windows_mute"
        return last.shut

    def listen(self) -> Callable[[], None]:
        """Starts the thread, once, and gives what closes it. What a read registered in
        Windows goes only when its thread ends, so the close waits for a slow answer.
        MUTE_HANG_S is for a call that never answers."""
        hears = Thread(None, self.keep, "hear", daemon=True)
        hears.start()

        def close() -> None:
            self._closed.set()
            hears.join(MUTE_HANG_S)

        return close

    def keep(self) -> None:
        held: TargetRead | None = None
        while not self._closed.wait(MUTE_POLL_S):
            held = self.read_once(held)

    def read_once(self, held: TargetRead | None) -> TargetRead | None:
        """One turn: reads the mute of the target, with the read that the last one gave.
        After one that gave none, the turns that come before `again` do nothing, unless
        the microphone changed: each change makes a new `_choice`. When it changes, or
        the close comes, before the read begins, none begins, and `shut` sees nothing of
        the turn."""
        target, last, choice = self._target, self._last, self._choice
        same = last.target == target
        waits = same and last.choice is choice and perf_counter() < last.again
        if target == 0 or waits or self._closed.is_set():
            return None
        read: ReadMute | None = None
        began, kept = -math.inf, None
        shut: Blocked | None = "windows_mute"
        try:
            read = held[1] if held and held[0] == target else self._mute_of(target)
            if self._closed.is_set() or self._target != target:
                return None
            if read is None:
                shut = "unknown_mic"
            else:
                began, muted = perf_counter(), read()
                kept = None if muted is None else (target, read)
                shut = None if muted is False else shut
        except Exception as error:
            diagnostics.fault(error, "hear")
            if read is None and (self._closed.is_set() or self._target != target):
                return None
        self._shuts += shut is not None
        told = self._shuts if shut else last.told if same else 0
        again = -math.inf if kept else perf_counter() + MUTE_SEARCH_S
        self._last = Found(target, began, shut, told, choice, again)
        return kept
