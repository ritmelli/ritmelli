import numpy as np
import pytest
from bench import Bench, dll
from filter_test import (
    ANOTHER,
    APO_LOCKED,
    FORMAT_NOT_SUPPORTED,
    MICROPHONE,
    Open,
    noise,
    raw,
)
from filter_test import layout as layout
from filter_test import name as name
from filter_test import now as now
from filter_test import opened as opened
from filter_test import pytestmark as pytestmark
from filter_test import text as text
from numpy.typing import NDArray

from ritmelli.audio.messages import BLOCK, RATE
from ritmelli.audio.ring import Layout, target_of
from ritmelli.features.voice.ops.preset import HEADER, LEVELER, MAGIC, VERSION
from ritmelli.machine.installed import FILTER_CLSID, HOST_CLSIDS

NO_INTERFACE = 0x80004002 - (1 << 32)
ECHO_CANCELLER = "{25385759-3236-4101-A943-25693DFB5D2D}"
SYSTEM_EFFECTS_2 = "{BAFE99D2-7436-44CE-9E0E-4D89AFBFFF56}"
SYSTEM_EFFECTS_3 = "{C58B31CD-FC6A-4255-BC1F-AD29BB0A4A17}"
HALF = np.float32(0.5)
TENTH = np.float32(0.1)


def plays(
    bench: Bench,
    voice: NDArray[np.float32],
    wanted: NDArray[np.float32],
    silent: bool = False,
    marked: bool = False,
) -> None:
    heard, mark = bench.block(voice, silent)
    np.testing.assert_array_equal(heard, wanted)
    assert mark == marked


def by_the_vendor(voice: NDArray[np.float32]) -> NDArray[np.float32]:
    return np.where(np.abs(voice) < 0.25, np.float32(0), voice)


def halving(rate: int) -> bytes:
    return HEADER.pack(MAGIC, VERSION, rate, 0.5, 0, 0, 0, 0, *LEVELER)


def test_the_vendor_runs_and_then_come_the_voice_effect_the_mute_and_the_music(
    opened: Open, layout: Layout
) -> None:
    ring, host = opened(MICROPHONE, host=True, channels=2)
    voice, music = noise(3, 10, BLOCK, 2) * HALF, noise(4, 9, BLOCK, 2) * TENTH
    left, quiet = by_the_vendor(voice), np.zeros_like(voice[0])
    halved = left.mean(axis=2, keepdims=True) * HALF
    for turn, elsewhere in enumerate((0, target_of(ANOTHER))):
        ring.target(elsewhere)
        ring.write(music[turn])
        plays(host, voice[turn], left[turn])
    ring.target(target_of(MICROPHONE))
    plays(host, voice[2], left[2])
    host.unlock()
    assert ring.readers() == ()
    host.lock()
    assert len(ring.readers()) == 1
    ring.write(music[3])
    plays(host, voice[3], left[3] + music[3])
    ring.write(music[4])
    plays(host, voice[4], music[4], silent=True)
    plays(host, voice[5], quiet, silent=True, marked=True)
    ring.heartbeat(True)
    ring.write(music[6])
    plays(host, voice[6], music[6])
    ring.heartbeat(False)
    seq = ring.preset(halving(RATE))
    ring.write(music[7])
    plays(host, voice[7], halved[7] + music[7])
    assert ring.preset_state() == (seq, 0)
    ring.heartbeat(True)
    ring.write(music[8])
    plays(host, voice[8], music[8])
    np.testing.assert_array_equal(np.concatenate(ring.voice_fx()), halved[7:9].ravel())
    host.unlock()
    places = layout.constants["MICFX_LEITORES"]
    opened(*[MICROPHONE] * places)
    host.lock()
    assert len(ring.readers()) == places
    plays(host, voice[9], quiet)


def test_a_voice_only_filter_gives_the_app_the_raw_voice_and_leaves_the_rest_to_the_host(
    opened: Open,
) -> None:
    ring, efx = opened(MICROPHONE, rate=44100)
    _, host = opened(MICROPHONE, host=True, rate=44100)
    voice = noise(5, 6, 441) * HALF
    left, quiet = by_the_vendor(voice), np.zeros_like(voice[0])
    ring.target(target_of(MICROPHONE))
    efx.unlock()
    for on in (True, False, True):
        efx.voice_only(on)
        efx.lock()
        assert len(ring.readers()) == (not on)
        efx.unlock()
    efx.lock()
    ring.heartbeat(True)
    plays(efx, voice[0], quiet)
    ring.heartbeat(False)
    seq = ring.preset(halving(44100))
    plays(efx, voice[1], voice[1])
    plays(host, voice[1], left[1] * HALF)
    assert ring.preset_state() == (seq, 0)
    ring.heartbeat(True)
    plays(efx, voice[2], voice[2])
    plays(host, voice[2], quiet)
    halved = left[1:3].ravel() * HALF
    np.testing.assert_array_equal(np.concatenate(ring.voice_fx()), halved)
    np.testing.assert_array_equal(raw(ring), voice[:3].ravel())
    assert len(ring.readers()) == 1
    ring.preset(b"")
    ring.heartbeat(False)
    efx.voice_only(False)
    plays(efx, quiet, quiet)
    assert len(ring.readers()) == 2
    ring.write(noise(6, 2 * BLOCK, 2) * TENTH)
    music = np.array(efx.block(quiet)[0], np.float32)
    assert music.any()
    plays(host, voice[3], left[3] + music)
    efx.voice_only(True)
    plays(efx, voice[4], voice[4])
    assert len(ring.readers()) == 1
    plays(efx, voice[5], quiet, silent=True, marked=True)


def test_a_host_answers_as_its_vendor_and_lets_go_of_it_when_closed_or_refused(
    opened: Open,
) -> None:
    _, efx = opened(MICROPHONE)
    _, host = opened(MICROPHONE, host=True)
    both = efx, host
    assert [each.clsid() for each in both] == [FILTER_CLSID, HOST_CLSIDS[0]]
    assert [each.answers(ECHO_CANCELLER) for each in both] == [False, True]
    assert [each.answers(SYSTEM_EFFECTS_2) for each in both] == [True, False]
    assert [each.answers(SYSTEM_EFFECTS_3) for each in both] == [False, False]
    alive = dll().bench_alive()
    assert alive > len(both)
    for call, error in (
        (host.lock, APO_LOCKED),
        (lambda: host.voice_only(True), NO_INTERFACE),
        (lambda: opened(MICROPHONE, host=True, rate=1), FORMAT_NOT_SUPPORTED),
    ):
        with pytest.raises(OSError) as refused:
            call()
        assert refused.value.winerror == error
    assert dll().bench_alive() == alive
    efx.close()
    host.close()
    assert dll().bench_alive() == 0
    for call in (
        host.clsid,
        lambda: host.answers(ECHO_CANCELLER),
        lambda: host.voice_only(True),
    ):
        with pytest.raises(ValueError, match="close already freed this filter"):
            call()
