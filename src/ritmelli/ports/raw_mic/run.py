import math
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Lock, Thread
from time import perf_counter
from typing import NamedTuple, Self

from ritmelli import diagnostics
from ritmelli.audio.raw_voice.gate import Blocked, Gate, Look, RawBlock
from ritmelli.audio.ring import Layout, RawLook
from ritmelli.ports.raw_mic.tuning import (
    AREA_WAIT_S,
    MUTE_POLL_S,
    RAW_KEEP_S,
    RAW_LOOK_S,
    RAW_TRY_S,
)
from ritmelli.ports.raw_mic.windows_mute import ReadMute, WindowsMute
from ritmelli.ports.realtime.run import sound_thread
from ritmelli.ports.shared_memory.filter_ring import OpenedRing, opened_ring

FROM_AREA = -1


class OpenedArea(NamedTuple):
    """The raw voice area, open. The `voice_ms` of its look is the age of its newest
    block, and past `stopped_ms` it has stopped."""

    look: Callable[[], RawLook]
    stopped_ms: int
    close: Callable[[], None]


@dataclass
class Trial:
    area: OpenedArea
    until: float
    serves: bool = False


class AreaOrRing:
    """The raw voice from the area while it serves, and from the ring otherwise.

    The filter writes to the area only under a permission, so a still one may be alive.
    Each new permission tries it: a block within AREA_WAIT_S makes it the source until
    it stops or raises, and then the ring answers until the next permission. FROM_AREA,
    no owner the ring can have, makes the gate start over at each change of source.
    """

    def __init__(
        self,
        ring: Callable[[], RawLook],
        close_ring: Callable[[], None],
        open_area: Callable[[], OpenedArea | None],
        now: Callable[[], float],
    ) -> None:
        self._ring, self._close_ring = ring, close_ring
        self._open_area, self._now = open_area, now
        self._area: OpenedArea | None = None
        self._trial: Trial | None = None
        self._permission = 0

    def raw_voice(self) -> RawLook:
        """Looks at the ring each time, so it has no old sound to give when it is the
        source again."""
        look = self._ring()
        try:
            seen = self._from_area(look.permission)
        except Exception as error:
            self._trial = seen = None
            diagnostics.fault(error, "look")
        return look if seen is None else seen

    def close(self) -> None:
        area, self._area, self._trial = self._area, None, None
        if area is not None:
            area.close()
        self._close_ring()

    def _from_area(self, permission: int) -> RawLook | None:
        if permission != self._permission:
            self._permission = permission
            self._area = area = self._area or self._open_area()
            self._trial = Trial(area, self._now() + AREA_WAIT_S) if area else None
        trial = self._trial
        if trial is None:
            return None
        seen = trial.area.look()
        if len(seen.pcm):
            trial.serves = True
        if trial.serves:
            over = seen.voice_ms > trial.area.stopped_ms
        else:
            over = seen.whole and self._now() > trial.until
        if over:
            self._trial = None
        if over or not trial.serves:
            return None
        return seen._replace(source=(FROM_AREA, *seen.source))


class RawMic:
    """The raw voice of the microphone in use, for a session. `blocked` is why none of
    it may leave, or None. `take` gives what may, each block once, and never waits. What
    nobody takes for RAW_KEEP_S goes, and the voice after it is a new generation."""

    def __init__(
        self, open_ring: Callable[[], OpenedRing | None], windows: WindowsMute
    ) -> None:
        self._open_ring, self._windows = open_ring, windows
        self._gate = Gate()
        self._opened: OpenedRing | None = None
        self._retry_at = -math.inf
        self._told: str | None = None
        self._allowed = False
        self._unseen: Blocked | None = None
        self._origin: tuple[object, ...] | None = None
        self._ready = deque[tuple[float, RawBlock]]()
        self._lock, self._closed = Lock(), Event()
        self._threads: list[tuple[Thread, float | None]] = []

    @classmethod
    def open(cls, abi: Path, mute_of: Callable[[int], ReadMute | None]) -> Self:
        layout = Layout.parse((abi / "ring.layout.json").read_text("utf-8"))
        return cls(lambda: opened_ring(layout), WindowsMute(mute_of)).listen()

    def listen(self) -> Self:
        looks = Thread(None, self._keep_looking, "look", daemon=True)
        hears = Thread(None, self._windows.keep, "hear", (self._closed,), daemon=True)
        self._threads = [(looks, None), (hears, MUTE_POLL_S)]
        for thread, _ in self._threads:
            thread.start()
        return self

    @property
    def blocked(self) -> Blocked | None:
        with self._lock:
            return self._gate.blocked or self._unseen

    def allow(self, on: bool) -> None:
        with self._lock:
            self._allowed = on
            if not on:
                self._unseen = "call_mute"
                self._ready.clear()

    def take(self) -> tuple[RawBlock, ...]:
        with self._lock:
            ready = tuple(block for _, block in self._ready)
            self._ready.clear()
        return ready

    def close(self) -> None:
        """Waits only MUTE_POLL_S for a read of the mute that hangs: its thread touches
        no ring, and ends once Windows answers."""
        self._closed.set()
        for thread, most in self._threads:
            thread.join(most)
        with self._lock:
            self._let_go()

    def look(self) -> None:
        """One turn of the thread that looks, the only one that reads the ring."""
        with self._lock:
            try:
                self._pass_on(perf_counter())
            except Exception as error:
                self._let_go()
                told, self._told = self._told, repr(error)
                if told != self._told:
                    diagnostics.fault(error, "look")

    def _keep_looking(self) -> None:
        leave = sound_thread()
        while not self._closed.wait(RAW_LOOK_S):
            self.look()
        leave()

    def _pass_on(self, now: float) -> None:
        if self._opened is None and now >= self._retry_at:
            self._retry_at = now + RAW_TRY_S
            self._opened = self._open_ring()
        if self._opened is None:
            return
        seen: Look = self._opened[0].raw_voice()
        origin = seen.permission, seen.rate, seen.source
        if self._ready and now - self._ready[0][0] > RAW_KEEP_S:
            self._unseen = "late"
        shut, self._unseen = self._unseen or self._windows.shut(seen.target), None
        given = self._gate.take(now, seen, shut if self._allowed else "call_mute")
        if origin != self._origin or self._gate.blocked is not None:
            self._ready.clear()
        self._origin = origin
        self._ready.extend((now, block) for block in given)

    def _let_go(self) -> None:
        opened, self._opened = self._opened, None
        self._windows.shut(0)
        self._gate.take(perf_counter(), None, None)
        self._ready.clear()
        if opened is not None:
            opened[1]()
