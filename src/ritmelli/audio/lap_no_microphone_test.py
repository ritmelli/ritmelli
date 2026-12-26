import random

import numpy as np

from ritmelli.audio.device import Memory, NoMicrophone, Nothing
from ritmelli.audio.lap_test import Fake
from ritmelli.audio.lap_voice_test import Bench
from ritmelli.audio.messages import CutVoice, MonitorVoice, Preset
from ritmelli.audio.ring_voice_by_app_test import Doubled

QUEUED = 16
SWITCH = 9


def ran(bench: Bench, laps: range) -> None:
    for lap in laps:
        bench.lap.run(lap * 0.0101)


def voiced(memory: Memory) -> int:
    return sum(bool(block.any()) for block in memory.blocks)


def test_the_rest_of_a_converted_voice_never_plays_in_the_speakers_or_later() -> None:
    heard = list[int]()
    for alone in (False, True):
        ring, speakers = Fake(), Memory()
        ring.voice_track_lives = True
        ring.voice_track_spoken = np.full(QUEUED * 480, 0.5, np.float32)
        bench = Bench(ring)
        bench.inbox.append(CutVoice(on=True))
        bench.lap.port = (Nothing(), 7)
        ran(bench, range(SWITCH))
        bench.lap.port = (NoMicrophone(speakers) if alone else speakers, 7)
        ran(bench, range(SWITCH, 30))
        bench.lap.port = (bench.device, 7)
        ran(bench, range(30, 50))
        heard.append(voiced(speakers))
        assert len(speakers.blocks) == 30 - SWITCH
        assert (len(bench.device.blocks), voiced(bench.device)) == (20, 0)
    assert heard == [QUEUED - SWITCH, 0]


def test_the_voice_of_a_filter_before_the_next_list_reaches_only_the_game() -> None:
    heard = list[int]()
    for alone in (False, True):
        ring, speakers = Fake(5), Memory()
        ring.hz, ring.lost, ring.answer = 48000, True, (2, 1)
        bench = Bench(ring)
        bench.chains[b"app"] = Doubled()
        bench.inbox.extend([MonitorVoice(on=True, level=0.8), Preset(1, b"fx", b"app")])
        bench.lap.port = (NoMicrophone(speakers) if alone else speakers, 7)
        ran(bench, range(5))
        ring.spoken = (np.full(480, 0.25, np.float32),)
        speakers.voices.append(np.full(480, 0.5, np.float32))
        ran(bench, range(5, 50))
        heard.append(voiced(speakers))
        game = [value for call, value in ring.calls if call == "write" and value]
        assert (game, len(speakers.voices)) == ([0.5], alone)
    assert heard == [1, 0]


def _drawn(draw: random.Random, bench: Bench, ring: Fake) -> None:
    voice = np.full(480 * draw.randint(1, 16), 0.5, np.float32)
    match draw.randrange(7):
        case 0:
            bench.inbox.append(MonitorVoice(on=draw.random() < 0.8, level=0.8))
        case 1:
            bench.inbox.append(CutVoice(on=draw.random() < 0.5))
        case 2:
            ring.spoken = (voice,)
        case 3:
            ring.voice_track_lives = not ring.voice_track_lives
        case 4:
            ring.voice_track_spoken = voice
        case 5:
            ring.owners, ring.waiting = draw.choice([(), (5,)]), 0
        case _:
            bench.device.voices.append(voice[:480])


def test_in_any_order_a_voice_plays_in_the_headset_and_never_in_the_speakers() -> None:
    draw, ring = random.Random(1213), Fake()
    ring.hz = 48000
    bench, speakers = Bench(ring), Memory()
    devices = (bench.device, Nothing(), NoMicrophone(speakers))
    for lap in range(6000):
        if lap % 20 == 0:
            bench.lap.port = (draw.choice(devices), 7)
        _drawn(draw, bench, ring)
        ran(bench, range(lap, lap + 1))
    assert voiced(bench.device) > 100 and len(speakers.blocks) > 100
    assert voiced(speakers) == 0
