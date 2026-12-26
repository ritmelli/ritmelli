import sys
import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing
from typing import Any

import numpy as np
import pytest
from bench import Bench, clock, dll, meanwhile
from numpy.typing import NDArray

from ritmelli.audio.messages import BLOCK
from ritmelli.audio.ring import Layout, Ring, target_of
from ritmelli.audio.ring_test import text as text
from ritmelli.ports.shared_memory.run import open_existing, tick_ms

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a Windows DLL")

NOW = 1 << 40
APO_LOCKED = 0x887D000A - (1 << 32)
FORMAT_NOT_SUPPORTED = 0x887D0003 - (1 << 32)
INVALID_ARGUMENT = 0x80070057 - (1 << 32)
MICROPHONE = "{a1b2c3d4-0000-4000-8000-000000000001}"
ANOTHER = "{a1b2c3d4-0000-4000-8000-000000000002}"
Open = Callable[..., tuple[Ring, *tuple[Bench, ...]]]


def noise(seed: int, *shape: int) -> NDArray[np.float32]:
    return np.random.default_rng(seed).uniform(-1, 1, shape).astype(np.float32)


ONE = noise(1, BLOCK)
TWO = noise(2, BLOCK)


@pytest.fixture
def layout(text: str) -> Layout:
    return Layout.parse(text)


@pytest.fixture
def now() -> list[int]:
    return [NOW]


@pytest.fixture
def name() -> str:
    return rf"Local\RitmelliTest{uuid.uuid4().hex}"


@pytest.fixture
def opened(name: str, layout: Layout, now: list[int]) -> Iterator[Open]:
    closes = ExitStack()

    def on_a_test_ring(
        *microphones: str | None, **sound: Any
    ) -> tuple[Ring, *tuple[Bench, ...]]:
        made = (closing(Bench(name, each, **sound)) for each in microphones)
        filters = [*map(closes.enter_context, made)]
        mapped = open_existing(name, layout.size)
        assert mapped is not None
        closes.callback(mapped.close)
        return Ring(mapped.memory, layout, lambda: now[0]), *filters

    clock(NOW)
    yield on_a_test_ring
    clock(-1)
    closes.close()
    assert open_existing(name, layout.size) is None
    assert dll().bench_alive() == 0


def raw(ring: Ring) -> list[float]:
    views, _ = ring.voice()
    return [sample for view in views for sample in view.tolist()]


def test_with_no_effect_the_voice_passes_bit_for_bit_and_silence_stays_silence(
    opened: Open,
) -> None:
    ring, bench = opened(None, rate=44100, channels=2)
    ring.target(1)
    voice = noise(3, 441, 2)
    assert bench.block(voice) == (voice.tolist(), False)
    assert raw(ring) == voice.mean(axis=1).tolist()
    assert ring.voice_rate() == 44100
    assert bench.block(voice, silent=True) == (np.zeros_like(voice).tolist(), True)


def test_a_muted_voice_reaches_the_app_and_not_the_game_until_the_app_stops(
    opened: Open, layout: Layout, now: list[int]
) -> None:
    ring, bench = opened(None, channels=2)
    ring.target(1)
    voice = noise(3, BLOCK, 2)
    spoken = voice.tolist(), False
    muted = np.zeros_like(voice).tolist(), False
    ring.heartbeat(True)
    assert bench.block(voice) == muted
    assert raw(ring) == voice.mean(axis=1).tolist()
    ring.heartbeat(False)
    assert bench.block(voice) == spoken
    ring.heartbeat(True)
    clock(NOW + layout.constants["MICFX_APP_MS"] - 1)
    assert bench.block(voice) == muted
    clock(NOW + layout.constants["MICFX_APP_MS"])
    assert bench.block(voice) == spoken
    clock(-1)
    assert bench.block(voice) == muted
    now[0] = tick_ms() - layout.constants["MICFX_APP_MS"]
    ring.heartbeat(True)
    assert bench.block(voice) == spoken


def test_a_filter_that_does_not_know_its_microphone_writes_for_any_target(
    opened: Open,
) -> None:
    ring, aware, unaware = opened(MICROPHONE, None)
    ring.target(target_of(ANOTHER))
    assert aware.block(ONE) == (ONE.tolist(), False)
    assert raw(ring) == []
    unaware.block(TWO)
    assert raw(ring) == TWO.tolist()
    ring.target(0)
    unaware.block(TWO)
    assert raw(ring) == []
    ring.target(target_of(MICROPHONE))
    aware.block(ONE)
    assert raw(ring) == ONE.tolist()


def test_of_two_filters_on_a_microphone_one_writes_and_the_other_takes_over(
    opened: Open, layout: Layout
) -> None:
    ring, first, second = opened(MICROPHONE, MICROPHONE)
    ring.target(target_of(MICROPHONE))
    first.block(ONE)
    second.block(TWO)
    assert raw(ring) == ONE.tolist()
    first.unlock()
    second.block(TWO)
    assert raw(ring) == TWO.tolist()
    first.lock()
    with pytest.raises(OSError) as refused:
        first.lock()
    assert refused.value.winerror == APO_LOCKED
    with pytest.raises(OSError) as refused:
        opened(MICROPHONE, rate=1)
    assert refused.value.winerror == FORMAT_NOT_SUPPORTED
    with pytest.raises(OSError) as refused:
        opened(MICROPHONE, channels=0)
    assert refused.value.winerror == INVALID_ARGUMENT
    clock(NOW + layout.constants["MICFX_BATIDA_MS"])
    first.block(ONE)
    assert raw(ring) == []
    clock(NOW + layout.constants["MICFX_BATIDA_MS"] + 1)
    first.block(ONE)
    second.block(TWO)
    assert raw(ring) == ONE.tolist()


def test_two_filters_that_open_at_once_take_a_place_each_and_miss_no_music(
    opened: Open, layout: Layout, now: list[int]
) -> None:
    ring, first, second, *gone = opened(*[MICROPHONE] * 4, channels=2)
    ring.target(target_of(MICROPHONE))
    ring.voice_track_on(True)
    silence = np.zeros((BLOCK, 2), np.float32)
    music = noise(4, BLOCK, 2).clip(-0.5, 0.5)
    for each in gone:
        each.block(silence)
    clock(NOW + 300)
    first.unlock()
    first.lock()
    for turn in (1, 2):
        first.unlock()
        second.unlock()
        ring.write(np.zeros((layout.constants["MICFX_QUADROS"], 2), np.float32))
        now[0] = NOW + turn * (layout.constants["MICFX_BATIDA_MS"] + 1)
        clock(now[0])
        ring.voice_track_write(silence[:, 0])
        meanwhile(
            first.lock,
            lambda: [second.lock(), ring.write(music[ring.voice_track_queued() :])],
        )
        assert len(ring.readers()) == 2
        ring.write(music)
        assert first.block(silence) == (music.tolist(), False)
        assert second.block(silence) == (music.tolist(), False)
        assert second.block(silence) == (music.tolist(), False)


def test_a_closed_filter_is_freed_once_and_refuses_each_call(opened: Open) -> None:
    _, bench = opened(None)
    bench.close()
    bench.close()
    for call in (lambda: bench.block(ONE), bench.lock, bench.unlock):
        with pytest.raises(ValueError, match="close already freed this filter"):
            call()
