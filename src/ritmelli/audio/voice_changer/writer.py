import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from queue import SimpleQueue
from time import monotonic, perf_counter, sleep
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from ritmelli import diagnostics
from ritmelli.audio.core.voice import To48k
from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.voice_changer.tuning import BATCH, CUSHION_MS, HOLD_S, STALL_S


class VoiceTrack(Protocol):
    def voice(self) -> tuple[tuple[NDArray[np.float32], ...], int]: ...

    def voice_track_on(self, on: bool) -> None: ...

    def voice_track_heartbeat(self) -> None: ...

    def voice_track_write(self, samples: NDArray[np.float32]) -> int: ...

    def voice_track_queued(self) -> int: ...


class Converting(Protocol):
    @property
    def frozen_f0(self) -> NDArray[np.float32]: ...

    def convert(self, batch: NDArray[np.float32]) -> NDArray[np.float32]: ...

    def shift_to(self, semitones: float) -> None: ...


class Measuring(Protocol):
    def add(self, f0: NDArray[np.float32]) -> float: ...

    def done(self) -> tuple[float, float] | None: ...


@dataclass
class Stats:
    batches: int
    dry_outs: int
    convert_ms_max: float
    mic_rate: int


class Writer:
    def __init__(
        self,
        track: VoiceTrack,
        converter: Converting,
        measuring: Measuring | None,
        say: Callable[[str], None],
        enter_realtime: Callable[[], Callable[[], None]],
    ) -> None:
        self._track = track
        self._converter = converter
        self._measuring = measuring
        self._twelfth: int | None = None
        self._say = say
        self._enter_realtime = enter_realtime
        self._to48k = To48k(int(BATCH))
        self._heard = np.zeros(0, np.float32)
        self._todo = SimpleQueue[NDArray[np.float32] | None]()
        self._in_flight = deque[float]()
        self._done = deque[NDArray[np.float32]]()
        self._held: list[NDArray[np.float32]] = []
        self._started_at: float | None = None
        self._dry = False
        self._stopped = False
        self.stats = Stats(0, 0, 0.0, 0)
        self.error: str | None = None
        self._conversion = threading.Thread(target=self._convert_all, daemon=True)

    def run(self, running: Callable[[], bool]) -> None:
        leave = self._enter_realtime()
        self._conversion.start()
        try:
            while running() and self.error is None:
                self._turn(monotonic())
                sleep(0.001)
        finally:
            self._stopped = True
            self._todo.put(None)
            self._track.voice_track_on(False)
            leave()

    def _turn(self, now: float) -> None:
        self._hear(now)
        while self._done:
            self._take(self._done.popleft(), now)
        if self._started_at is None:
            return
        self._track.voice_track_heartbeat()
        if self._track.voice_track_queued() or now >= self._started_at + HOLD_S:
            for converted in self._held:
                self._track.voice_track_write(converted)
            self.stats.batches += len(self._held)
            self._held.clear()
        dry = not self._track.voice_track_queued()
        if dry and not self._dry:
            self.stats.dry_outs += 1
        self._dry = dry
        if self._in_flight and now - self._in_flight[0] >= STALL_S:
            self.error = "stalled"
            stuck = self._conversion.ident
            diagnostics.stall(
                "stall.convert", opens=False, thread=stuck, seconds=STALL_S
            )

    def _hear(self, now: float) -> None:
        views, rate = self._track.voice()
        if rate:
            self.stats.mic_rate = rate
            mic_block = BLOCK * rate // RATE
            views = tuple(
                self._to48k((view[start : start + mic_block],), rate).copy()
                for view in views
                for start in range(0, len(view), mic_block)
            )
        self._heard = np.concatenate((self._heard, *views))
        while len(self._heard) >= BATCH:
            self._in_flight.append(now)
            self._todo.put(self._heard[: int(BATCH)])
            self._heard = self._heard[int(BATCH) :]

    def _take(self, converted: NDArray[np.float32], now: float) -> None:
        self._in_flight.popleft()
        if self._in_flight:
            self._in_flight[0] = now
        if self._started_at is None:
            self._started_at = now
            self._track.voice_track_on(True)
            cushion = np.zeros(int(RATE * CUSHION_MS / 1000), np.float32)
            self._track.voice_track_write(cushion)
            self._say("ready")
        self._held.append(converted)

    def _convert_all(self) -> None:
        leave = self._enter_realtime()
        try:
            while not self._stopped and (batch := self._todo.get()) is not None:
                began = perf_counter()
                converted = self._converter.convert(batch)
                if (measuring := self._measuring) is not None:
                    converted = self._measure(measuring, converted)
                took_ms = (perf_counter() - began) * 1000
                self.stats.convert_ms_max = max(self.stats.convert_ms_max, took_ms)
                self._done.append(converted)
        except Exception as error:
            diagnostics.fault(error, "convert")
            self.error = f"{type(error).__name__}: {error}"
        finally:
            leave()

    def _measure(
        self, measuring: Measuring, converted: NDArray[np.float32]
    ) -> NDArray[np.float32]:
        progress = measuring.add(self._converter.frozen_f0)
        twelfth = int(progress * 12)
        if progress and twelfth != self._twelfth:
            self._twelfth = twelfth
            self._say(f"listening {progress:.3f}")
        if progress >= 1.0 and (measured := measuring.done()) is not None:
            speaker_hz, shift = measured
            self._converter.shift_to(shift)
            self._measuring = None
            self._say(f"measured {speaker_hz:.1f} {shift:.2f}")
        return np.zeros_like(converted)
