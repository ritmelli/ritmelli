from collections import deque

import numpy as np

from ritmelli.audio.core.deck import Deck
from ritmelli.audio.core.meters import Headroom, Laps, Levels
from ritmelli.audio.core.mixer import Mixer
from ritmelli.audio.core.mixer_test import TUNING
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.device import Memory
from ritmelli.audio.lap_test import Fake, Opener
from ritmelli.audio.messages import (
    AudioCommand,
    AudioEvent,
    CutVoice,
    Load,
    MicRate,
    MonitorMusic,
    MonitorVoice,
    RingFailed,
)
from ritmelli.audio.ring import Chain, Lap


class Bench:
    def __init__(self, *rings: Fake | None) -> None:
        self.inbox = deque[AudioCommand]([MonitorVoice(on=True, level=1.0)])
        self.events = deque[AudioEvent]()
        self.chains: dict[bytes, Chain | str] = {}
        self.deck = Deck(4)
        self.levels = levels = Levels(0.5)
        mixer = Mixer(
            [self.deck], Splice(0), levels, self.inbox, self.events, {}, *TUNING
        )
        self.lap = Lap(
            Opener(*rings),
            mixer,
            levels,
            Laps(200),
            Headroom(48000),
            self.events,
            lambda: "playing",
            lambda app: self.chains.get(app, "missing"),
        )
        self.device = Memory()
        self.lap.port = (self.device, 7)

    def heard(self) -> list[float]:
        return [float(block[-1, 0]) for block in self.device.blocks if block.any()]


def test_the_fallback_voice_comes_in_0_2_s_after_the_last_ring_voice() -> None:
    ring = Fake()
    ring.hz = 48000
    bench = Bench(ring)
    bench.device.voices.append(np.full(480, 0.5, np.float32))
    bench.lap.run(0.0)
    ring.spoken = (np.full(480, 0.25, np.float32),)
    bench.lap.run(0.25)
    for now in (0.35, 0.45):
        bench.device.voices.append(np.full(480, 0.5, np.float32))
        bench.lap.run(now)
    assert bench.heard() == [0.5, 0.25, 0.5]


def test_the_voice_keeps_the_newest_8_blocks() -> None:
    ring = Fake(5)
    ring.hz = 48000
    bench = Bench(ring)
    voice = np.arange(5000, dtype=np.float32)
    voice /= 8192
    for now, start in [(0.0, 0), (1.0, 2500)]:
        ring.spoken, ring.waiting = (voice[start : start + 2500],), 2000
        bench.lap.run(now)
    for now in (2.0, 3.0, 4.0):
        ring.waiting = 0
        bench.lap.run(now)
    heard = np.concatenate([block[:, 0] for block in bench.device.blocks])
    assert (heard[:3840] == voice[959:4799]).all()


def test_the_mic_rate_comes_once_never_0_and_again_on_a_new_target_or_ring() -> None:
    ring = Fake()
    bench = Bench(ring, ring)
    for now, hz in [(0.0, 0), (0.25, 48000)]:
        ring.hz = hz
        bench.lap.run(now)
    bench.lap.port = (bench.device, 9)
    bench.lap.run(0.5)
    ring.broken = True
    bench.lap.run(0.75)
    ring.broken = False
    bench.lap.run(1.75)
    rates = [e for e in bench.events if isinstance(e, MicRate | RingFailed)]
    assert rates == [
        MicRate(hz=48000),
        MicRate(hz=48000),
        RingFailed(reason="the view is gone", fault={}),
        MicRate(hz=48000),
    ]


def test_with_no_reader_the_music_and_one_s_own_voice_reach_the_headphones() -> None:
    ring = Fake()
    ring.hz = 48000
    bench = Bench(ring)
    bench.inbox.extend(
        [
            Load(1, 0, 1, 0.0),
            MonitorMusic(on=True, level=0.5),
            MonitorVoice(on=True, level=0.25),
            CutVoice(on=True),
        ]
    )
    bench.lap.run(0.0)
    assert bench.deck.put(1, np.full((480, 2), 0.5, np.float32))
    ring.spoken = (np.full(480, 0.5, np.float32),)
    bench.lap.run(0.01)
    beats = [mute for call, mute in ring.calls if call == "heartbeat"]
    assert bench.heard() == [0.375]
    assert beats == [False, True]


def test_one_s_own_voice_is_scaled_to_its_level_in_float32() -> None:
    bench = Bench(Fake())
    bench.inbox.append(MonitorVoice(on=True, level=0.3))
    voice = np.linspace(-0.5, 0.5, 480, dtype=np.float32)
    bench.device.voices.append(voice)
    bench.lap.run(0.0)
    assert np.array_equal(bench.device.blocks[0][:, 0], voice * np.float32(0.3))
