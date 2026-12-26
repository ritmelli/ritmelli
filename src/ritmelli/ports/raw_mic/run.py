import math
from collections import deque
from collections.abc import Callable
from pathlib import Path
from threading import Event, Lock, Thread
from time import perf_counter
from typing import Self

from ritmelli import diagnostics
from ritmelli.audio.raw_voice.gate import Blocked, Gate, Look, RawBlock
from ritmelli.audio.ring import Layout
from ritmelli.ports.raw_mic.tuning import MUTE_POLL_S, RAW_KEEP_S, RAW_LOOK_S, RAW_TRY_S
from ritmelli.ports.raw_mic.windows_mute import ReadMute, WindowsMute
from ritmelli.ports.realtime.run import sound_thread
from ritmelli.ports.shared_memory.filter_ring import OpenedRing, opened_ring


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
