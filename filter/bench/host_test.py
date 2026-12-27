import numpy as np
import pytest
from bench import Bench, clock, dll
from filter_test import (
    ANOTHER,
    APO_LOCKED,
    FORMAT_NOT_SUPPORTED,
    MICROPHONE,
    NOW,
    Open,
    noise,
    raw,
)
from filter_test import layout as layout
from filter_test import now as now
from filter_test import opened as opened
from filter_test import pytestmark as pytestmark
from filter_test import text as text
from numpy.testing import assert_allclose, assert_array_equal
from numpy.typing import NDArray

from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.ring import Layout, Ring, target_of
from ritmelli.features.voice.ops.preset import HEADER, LEVELER, MAGIC, STAGES, VERSION
from ritmelli.machine.installed import FILTER_CLSID, HOST_CLSIDS

HALF = np.float32(0.5)
TENTH = np.float32(0.1)
LATE = np.array(((STAGES["delay"][0], 3), (BLOCK / RATE, 0, 1)), "2u4,3f8").tobytes()


def plays(
    ring: Ring,
    bench: Bench,
    voice: NDArray[np.float32],
    wanted: NDArray[np.float32],
    mute: bool | None = None,
    music: NDArray[np.float32] | None = None,
    track: NDArray[np.float32] | None = None,
    late: int = 0,
    silent: bool = False,
    marked: bool = False,
) -> None:
    if mute is not None:
        ring.heartbeat(mute)
    if music is not None:
        ring.write(music)
    ring.voice_track_on(track is not None)
    if track is not None:
        ring.voice_track_write(track)
    clock(NOW + late)
    heard, mark = bench.block(voice, silent)
    assert_array_equal(heard, wanted)
    assert mark == marked


def by_the_vendor(voice: NDArray[np.float32]) -> NDArray[np.float32]:
    return np.where(np.abs(voice) < 0.25, np.float32(0), voice)


def halving(rate: int, late: bytes = b"") -> bytes:
    return HEADER.pack(MAGIC, VERSION, rate, 0.5, 0, bool(late), 0, 0, *LEVELER) + late


def tone(rate: int, frames: int, hz: int = 440) -> NDArray[np.float32]:
    return TENTH * np.sin(np.arange(frames) * 2 * hz * np.pi / rate).astype(np.float32)


def test_the_vendor_runs_and_then_come_the_voice_effect_the_mute_and_the_music(
    opened: Open, layout: Layout
) -> None:
    ring, host = opened(MICROPHONE, host=True, channels=2)
    voice, music = noise(3, 10, BLOCK, 2) * HALF, noise(4, 9, BLOCK, 2) * TENTH
    left, quiet = by_the_vendor(voice), np.zeros_like(voice[0])
    halved = left.mean(axis=2, keepdims=True) * HALF
    for turn, elsewhere in enumerate((0, target_of(ANOTHER))):
        ring.target(elsewhere)
        plays(ring, host, voice[turn], left[turn], music=music[turn])
    ring.target(target_of(MICROPHONE))
    plays(ring, host, voice[2], left[2])
    host.unlock()
    assert ring.readers() == ()
    host.lock()
    assert len(ring.readers()) == 1
    plays(ring, host, voice[3], left[3] + music[3], music=music[3])
    plays(ring, host, voice[4], music[4], music=music[4], silent=True)
    plays(ring, host, voice[5], quiet, silent=True, marked=True)
    plays(ring, host, voice[6], music[6], mute=True, music=music[6])
    seq = ring.preset(halving(RATE))
    plays(ring, host, voice[7], halved[7] + music[7], mute=False, music=music[7])
    assert ring.preset_state() == (seq, 0)
    plays(ring, host, voice[8], music[8], mute=True, music=music[8])
    dies, places = layout.constants["MICFX_APP_MS"], layout.constants["MICFX_LEITORES"]
    plays(ring, host, voice[9], quiet, late=dies - 1)
    assert_array_equal(np.hstack(ring.voice_fx()), halved[7:].ravel())
    plays(ring, host, voice[8], left[8], late=dies)
    plays(ring, host, voice[5], quiet, silent=True)
    track, both = voice[0, :, 0], voice[0, :, :1] + music[0]
    ring.preset(halving(RATE, LATE))
    plays(ring, host, voice[6], both, mute=False, music=music[0], track=track)
    host.unlock()
    opened(*[MICROPHONE] * places)
    host.lock()
    assert len(ring.readers()) == places
    plays(ring, host, voice[9], quiet)
    plays(ring, host, voice[9], halved[9] + quiet)
    plays(ring, host, voice[9], quiet, mute=True)
    plays(ring, host, voice[9], quiet, track=track)
    ring.preset(b"")
    plays(ring, host, voice[9], quiet)
    plays(ring, host, quiet, quiet, track=track, silent=True)
    plays(ring, host, quiet, voice[1, :, :1] + quiet, mute=False, track=voice[1, :, 0])


def test_a_voice_only_filter_gives_the_app_the_raw_voice_and_leaves_the_rest_to_the_host(
    opened: Open, layout: Layout
) -> None:
    ring, efx = opened(MICROPHONE, rate=44100)
    _, host = opened(MICROPHONE, host=True, rate=44100)
    voice = noise(5, 10, 441) * HALF
    left, quiet = by_the_vendor(voice), np.zeros_like(voice[0])
    ring.target(target_of(MICROPHONE))
    for on in (True, True, False, False, True, True):
        efx.unlock()
        efx.voice_only(on=on)
        efx.lock()
        assert len(ring.readers()) == (not on)
    plays(ring, efx, voice[0], quiet, mute=True)
    plays(ring, efx, voice[6], voice[6], late=layout.constants["MICFX_APP_MS"])
    seq = ring.preset(halving(44100))
    plays(ring, efx, voice[1], voice[1], mute=False)
    plays(ring, efx, voice[7], voice[7], track=voice[0])
    plays(ring, efx, voice[8], quiet, mute=True)
    plays(ring, host, voice[1], left[1] * HALF, mute=False)
    assert ring.preset_state() == (seq, 0)
    plays(ring, efx, voice[2], voice[2], mute=True)
    plays(ring, host, voice[2], quiet)
    assert_array_equal(np.hstack(ring.voice_fx()), left[1:3].ravel() * HALF)
    assert_array_equal(raw(ring), voice[[0, 6, 1, 7, 8, 2]].ravel())
    assert len(ring.readers()) == 1
    ring.preset(b"")
    efx.voice_only(on=False)
    plays(ring, efx, quiet, quiet, mute=False)
    assert len(ring.readers()) == 2
    ring.write(noise(6, 2 * BLOCK, 2) * TENTH)
    music, rest = (np.array(efx.block(quiet)[0], np.float32) for _ in range(2))
    assert music.any()
    plays(ring, host, voice[3], left[3] + music)
    efx.voice_only(on=True)
    plays(ring, efx, voice[4], voice[4])
    assert len(ring.readers()) == 1
    plays(ring, efx, voice[5], quiet, silent=True, marked=True)
    seq = ring.preset(halving(RATE))
    plays(ring, host, voice[9], left[9] + rest)
    assert ring.preset_state() == (seq, 3)
    plays(ring, efx, voice[9], quiet, mute=True)


def test_a_host_passes_for_its_vendor_lets_go_of_it_and_adds_nothing_elsewhere(
    opened: Open, layout: Layout
) -> None:
    _, efx = opened(MICROPHONE)
    _, host = opened(MICROPHONE, host=True)
    assert [each.clsid() for each in (efx, host)] == [FILTER_CLSID, HOST_CLSIDS[0]]
    assert [each.answers() for each in (efx, host)] == [0b0010000, 0b1000000]
    assert dll().bench_alive() == 3
    for call, error in (
        (host.lock, APO_LOCKED),
        (lambda: opened(MICROPHONE, host=True, rate=1), FORMAT_NOT_SUPPORTED),
    ):
        with pytest.raises(OSError) as refused:
            call()
        assert refused.value.winerror == error
    assert dll().bench_alive() == 3
    efx.close()
    host.close()
    assert dll().bench_alive() == 0
    for call in (host.clsid, host.answers, lambda: host.voice_only(on=True)):
        with pytest.raises(ValueError, match="close already freed this filter"):
            call()
    ring, host = opened(MICROPHONE, host=True, channels=2)
    voice, music = noise(7, 3, BLOCK, 2) * HALF, noise(8, 2, BLOCK, 2) * TENTH
    left, quiet = by_the_vendor(voice), np.zeros_like(voice[0])
    empty, seq = quiet[:0, 0], ring.preset(halving(RATE, LATE))
    for turn, elsewhere in enumerate((0, target_of(ANOTHER))):
        ring.target(target_of(MICROPHONE))
        assert ring.readers() == ()
        plays(ring, host, voice[turn], quiet, mute=True)
        ring.target(elsewhere)
        plays(ring, host, voice[turn], left[turn], music=music[turn], track=empty)
    assert_array_equal(np.hstack(ring.voice_fx()), quiet.ravel())
    _, unaware = opened(None, host=True, rate=44100)
    ring.heartbeat(False)
    ring.voice_track_write(tone(RATE, 2 * BLOCK))
    ring.write(np.column_stack([tone(RATE, 2 * BLOCK), tone(RATE, 2 * BLOCK, 990)]))
    heard = np.array(unaware.block(voice[2].ravel()[:441])[0]) - 1.5 * tone(44100, 441)
    assert_allclose(heard[70:], tone(44100, 441, 990)[70:] / 2, atol=1e-4)
    ring.target(target_of(MICROPHONE))
    plays(ring, host, voice[2], quiet, mute=True)
    assert ring.preset_state() == (seq, 3)
    places = layout.constants["MICFX_LEITORES"]
    _, *_, last = opened(*[None] * places, host=True, rate=44100)
    plays(ring, last, voice[0].ravel()[:441], quiet.ravel()[:441])
    ring.target(0)
    plays(ring, unaware, voice[0].ravel()[:441], left[0].ravel()[:441])
