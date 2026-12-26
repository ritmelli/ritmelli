import threading
import time
from collections import deque
from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

from ritmelli.audio.core.meters import Headroom, Laps, Levels
from ritmelli.audio.core.mixer import Mixer, Out
from ritmelli.audio.device import Memory
from ritmelli.audio.messages import (
    AudioEvent,
    DryOut,
    Preset,
    ReadersChanged,
    RingFailed,
)
from ritmelli.audio.ring import Chain, Lap, Ring


class Fake(Ring):
    def __init__(self, *owners: int) -> None:
        self.owners = owners
        self.waiting = 0
        self.lost = False
        self.broken = False
        self.calls: list[tuple[str, object]] = []
        self.beat = threading.Event()
        self.spoken: tuple[NDArray[np.float32], ...] = ()
        self.fx_spoken: tuple[NDArray[np.float32], ...] = ()
        self.voice_track_spoken: NDArray[np.float32] = np.zeros(0, np.float32)
        self.voice_track_lives = False
        self.hz = 0
        self.seq = 0
        self.answer: tuple[int, int] = (0, 0)
        self.after: Callable[[str], None] = lambda _call: None

    def readers(self) -> tuple[int, ...]:
        if self.broken:
            raise OSError("the view is gone")
        owners = self.owners
        self.after("readers")
        return owners

    def queued(self) -> int:
        return 0 if self.lost else self.waiting

    def voice(self) -> tuple[tuple[NDArray[np.float32], ...], int]:
        spoken, self.spoken = self.spoken, ()
        return spoken, self.hz

    def voice_fx(self) -> tuple[NDArray[np.float32], ...]:
        fx_spoken, self.fx_spoken = self.fx_spoken, ()
        return fx_spoken

    def voice_track(self) -> NDArray[np.float32]:
        spoken = self.voice_track_spoken
        self.voice_track_spoken = spoken[:0]
        return spoken

    def voice_track_alive(self) -> bool:
        return self.voice_track_lives

    def preset(self, data: bytes) -> int:
        self.calls.append(("preset", data))
        self.seq += 2
        return self.seq

    def preset_state(self) -> tuple[int, int]:
        return self.answer

    def write(self, block: NDArray[np.float32]) -> int:
        self.calls.append(("write", float(block[0, 0])))
        self.waiting += len(block)
        self.after("write")
        return len(block)

    def heartbeat(self, mute: bool) -> None:
        self.calls.append(("heartbeat", mute))
        self.beat.set()

    def target(self, value: int) -> None:
        self.calls.append(("target", value))

    def voice_permission(self) -> int:
        return 0

    def session_voice(self, permission: int) -> None:
        pass

    def shut(self) -> None:
        self.calls.append(("closed", None))


class Opener:
    def __init__(self, *rings: Fake | Exception | None) -> None:
        self.rings = rings
        self.opened = 0

    def __call__(self) -> tuple[Ring, Callable[[], None]] | None:
        ring = self.rings[self.opened]
        self.opened += 1
        if isinstance(ring, Exception):
            raise ring
        return None if ring is None else (ring, ring.shut)


def no_dll(_app: bytes) -> str:
    return "missing"


class Render(Mixer):
    def __init__(self) -> None:
        self.count = 0
        self.game = np.zeros((480, 2), np.float32)
        self.headphones: NDArray[np.float32] | None = np.zeros((480, 2), np.float32)
        self.mute = False
        self.preset = None
        self.tones_taken = []
        self.broken = False

    def render(self) -> Out:
        if self.broken:
            raise OSError("the device is gone")
        self.count += 1
        self.game.fill(self.count)
        if self.headphones is not None:
            self.headphones.fill(-self.count)
        return Out(self.game, self.headphones)


class Bench:
    def __init__(
        self,
        opener: Callable[[], tuple[Ring, Callable[[], None]] | None],
        chain_of: Callable[[bytes], Chain | str] = no_dll,
    ) -> None:
        render, levels, laps = Render(), Levels(0.85), Laps(200)
        headroom, events = Headroom(48000), deque[AudioEvent]()
        self.lap = Lap(
            opener, render, levels, laps, headroom, events, lambda: "playing", chain_of
        )
        self.render, self.levels, self.laps = render, levels, laps
        self.headroom, self.events = headroom, events


def test_a_lap_tops_an_empty_ring_up_to_3_blocks_and_stops_past_2_queued() -> None:
    ring = Fake(5)
    lap = Bench(Opener(ring)).lap
    lap.run(0.0)
    ring.waiting = 961
    lap.run(0.25)
    ring.waiting = 960
    lap.run(0.5)
    ring.lost = True
    lap.run(0.75)
    beat = [("target", 0), ("heartbeat", False)]
    write = [("write", float(n)) for n in range(1, 8)]
    assert ring.calls == beat + write[:3] + beat + beat + write[3:4] + beat + write[4:]


def test_a_dry_out_counts_only_for_the_readers_served_the_lap_before() -> None:
    ring = Fake(5)
    bench = Bench(Opener(ring))
    for now, owners, waiting, level in [
        (0.0, (5,), 0, 0.1),
        (0.25, (5,), 0, 0.1),
        (0.5, (5, 6), 0, 0.1),
        (0.75, (), 0, 0.1),
        (1.0, (5, 6), 0, 0.1),
    ]:
        ring.owners, ring.waiting, bench.levels.now["out"] = owners, waiting, level
        bench.lap.run(now)
    assert list(bench.events) == [
        ReadersChanged(count=1),
        DryOut(at=0.25, lap_ms=250.0, state="playing", readers=1, level_db=-20.0),
        ReadersChanged(count=2),
        ReadersChanged(count=0),
        ReadersChanged(count=2),
    ]
    assert (bench.headroom.dry_outs, bench.headroom.min_ms) == (1, 0.0)
    assert (bench.laps.max_ms, int(bench.laps.counts.sum())) == (250.0, 5)


def test_a_dry_out_tells_the_stall_of_its_own_lap_when_it_is_the_longer() -> None:
    ring, stalls = Fake(5), list[float]()

    def slow(_app: bytes) -> str:
        began = time.perf_counter()
        time.sleep(0.04)
        ring.waiting = 0
        stalls.append((time.perf_counter() - began) * 1000)
        return "missing"

    bench = Bench(Opener(ring), slow)
    bench.lap.run(0.0)
    bench.render.preset = Preset(token=1, data=b"", app=b"app")
    bench.lap.run(0.002)
    [stall] = stalls
    [lap_ms] = [e.lap_ms for e in bench.events if isinstance(e, DryOut)]
    assert lap_ms >= stall


def test_with_no_reader_the_sound_renders_by_the_clock_and_never_past_0_2_s() -> None:
    opener = Opener(None, None)
    bench = Bench(opener)
    bench.lap.run(0.2)
    assert bench.render.count == 20
    bench.lap.run(0.5)
    assert (bench.render.count, opener.opened) == (21, 1)
    bench.lap.run(1.25)
    assert (bench.render.count, opener.opened) == (22, 2)
    assert not bench.events


def test_an_error_closes_the_ring_says_why_once_a_retry_and_reopens_in_1_s() -> None:
    ring = Fake(5)
    opener = Opener(ValueError("the ring has magic 0x0"), ring, ring)
    bench = Bench(opener)
    for now, broken in [(0.0, False), (1.0, False), (4.0, True)]:
        ring.broken = broken
        bench.lap.run(now)
    ring.broken, bench.render.broken = False, True
    bench.lap.run(4.5)
    bench.lap.run(5.0)
    assert opener.opened == 2
    bench.render.broken = False
    bench.lap.run(6.0)
    assert opener.opened == 3
    assert ring.calls.count(("closed", None)) == 1
    assert list(bench.events) == [
        RingFailed(reason="the ring has magic 0x0", fault={}),
        ReadersChanged(count=1),
        RingFailed(reason="the view is gone", fault={}),
        ReadersChanged(count=0),
        RingFailed(reason="the device is gone", fault={}),
        ReadersChanged(count=1),
    ]


def test_the_headphones_get_a_copy_of_each_block_with_a_reader_and_without() -> None:
    ring = Fake(5)
    bench = Bench(Opener(ring))
    device = Memory()
    bench.lap.port = (device, 9)
    bench.lap.run(1.0)
    ring.owners = ()
    bench.lap.run(1.05)
    assert [float(block[0, 0]) for block in device.blocks] == [-n for n in range(1, 9)]
    assert ring.calls[0] == ("target", 9)
    bench.render.headphones = None
    bench.lap.run(1.5)
    assert (len(device.blocks), bench.render.count) == (8, 9)
    assert list(bench.events) == [ReadersChanged(count=1), ReadersChanged(count=0)]
