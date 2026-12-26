import sys

import pytest
from filter_test import ANOTHER, MICROPHONE, ONE, TWO, Open, noise, raw
from filter_test import layout as layout
from filter_test import name as name
from filter_test import now as now
from filter_test import opened as opened

from ritmelli.audio.messages import BLOCK
from ritmelli.audio.ring import Layout, target_of
from ritmelli.audio.ring_test import text as text

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a Windows DLL")

MUSIC = noise(4, BLOCK, 2)


def test_with_every_slot_taken_the_voice_reaches_the_app_and_the_music_waits(
    opened: Open, layout: Layout
) -> None:
    ring, extra = opened(MICROPHONE)
    ring.target(target_of(MICROPHONE))
    _, first, *_ = opened(*[MICROPHONE] * layout.constants["MICFX_LEITORES"])
    for voice in (ONE, TWO):
        assert extra.block(voice) == (voice.tolist(), False)
        assert raw(ring) == voice.tolist()
        ring.write(MUSIC)
    first.unlock()
    extra.block(ONE)
    ring.write(MUSIC)
    assert extra.block(ONE) != (ONE.tolist(), False)


def test_off_the_target_the_voice_passes_as_it_came_and_the_app_gets_nothing(
    opened: Open,
) -> None:
    ring, bench = opened(MICROPHONE, rate=44100, channels=2)
    ring.target(target_of(MICROPHONE))
    voice = noise(3, 441, 2)
    bench.block(voice)
    assert raw(ring) == voice.mean(axis=1).tolist()
    assert len(ring.readers()) == 1
    ring.heartbeat(True)
    for target in (target_of(ANOTHER), 0):
        ring.target(target)
        ring.write(MUSIC)
        assert bench.block(voice) == (voice.tolist(), False)
        assert raw(ring) == []
    ring.target(target_of(MICROPHONE))
    assert ring.readers() == ()
    assert bench.block(voice) != (voice.tolist(), False)
