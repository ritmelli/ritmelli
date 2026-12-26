import sys
from random import Random

import numpy as np
import pytest
from bench import Bench, clock
from filter_test import ANOTHER, MICROPHONE, ONE, TWO, Open, noise, raw
from filter_test import layout as layout
from filter_test import name as name
from filter_test import now as now
from filter_test import opened as opened
from numpy.typing import NDArray
from session_voice_test import Session
from session_voice_test import session as session

from ritmelli.audio.messages import BLOCK, RATE, CutVoice
from ritmelli.audio.raw_voice.gate import Gate
from ritmelli.audio.ring import Layout, target_of
from ritmelli.audio.ring_test import text as text

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a Windows DLL")

MUSIC = noise(4, BLOCK, 2)


def stays_shut(session: Session) -> None:
    """Hear for longer than the gate takes to open: with no guard, a voice comes out."""
    session.hear(0.1)
    before = session.heard()
    session.hear(1.0)
    assert session.heard() == before
    session.until(lambda: session.raw.blocked == "unknown_mic")


@pytest.mark.timeout(60)
def test_a_microphone_with_no_id_shuts_the_voice_from_its_opening_to_its_close(
    session: Session,
) -> None:
    stranger = session.open(None)
    session.open(MICROPHONE, 0.04)
    session.share()
    stays_shut(session)
    stranger.close()
    session.talk()
    stranger = session.open(None)
    stays_shut(session)
    stranger.close()
    session.proves()


@pytest.mark.timeout(60)
def test_with_every_slot_taken_no_voice_leaves_until_one_frees(
    session: Session, layout: Layout
) -> None:
    slots = range(layout.constants["MICFX_LEITORES"])
    *_, last = [session.open(MICROPHONE) for _ in slots]
    session.share()
    stays_shut(session)
    last.close()
    session.proves()


@pytest.mark.timeout(60)
def test_a_mute_counts_while_another_program_on_the_microphone_stands_still(
    session: Session,
) -> None:
    session.open(MICROPHONE, 0.02)
    session.share()
    session.until(lambda: session.raw.blocked is None)
    other = session.open(MICROPHONE)
    for _ in range(3):
        session.talk()
        other.stall = 0.4
        session.hear(0.02, 0.1)
        session.forbid(CutVoice(True))
        session.hear(0.2, 0.4)
        session.permit(CutVoice(False))
    session.proves()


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
    ring, bench = opened(MICROPHONE)
    ring.target(target_of(MICROPHONE))
    bench.block(ONE)
    raw(ring)
    assert len(ring.readers()) == 1
    ring.heartbeat(True)
    for target in (target_of(ANOTHER), 0):
        ring.target(target)
        ring.write(MUSIC)
        assert bench.block(ONE) == (ONE.tolist(), False)
        assert raw(ring) == []
    ring.target(target_of(MICROPHONE))
    assert ring.readers() == ()
    assert bench.block(ONE) != (ONE.tolist(), False)


@pytest.mark.timeout(60)
def test_a_voice_that_comes_and_goes_between_two_looks_never_leaves(
    opened: Open, now: list[int]
) -> None:
    ring, chosen, other, stranger = opened(MICROPHONE, MICROPHONE, None)
    other.unlock()
    stranger.unlock()
    ring.target(target_of(MICROPHONE))
    ring.session_voice(1)
    gate, draw = Gate(), Random(1)
    heard = list[NDArray[np.float32]]()
    seen = 0

    def wait(least: int, most: int) -> int:
        now[0] += (ms := draw.randint(least, most))
        clock(now[0])
        return ms

    def look() -> bool:
        ring.heartbeat(False)
        looked = ring.raw_voice()
        heard.extend(block.pcm for block in gate.take(now[0] / 1000, looked, None))
        return bool((looked.pcm < 0).any())

    def speak(bench: Bench) -> None:
        until = now[0] + 720
        while now[0] < until:
            bench.block(np.ones(wait(10, 30) * RATE // 1000, np.float32))
            look()

    speak(chosen)
    for _ in range(500):
        wait(1, 8)
        chosen.unlock()
        wait(0, 8)
        stranger.lock()
        for _ in range(draw.randint(1, 2)):
            stranger.block(-np.ones(BLOCK, np.float32))
            wait(0, 8)
        stranger.unlock()
        chosen, other = draw.sample((chosen, other), 2)
        if draw.random() < 0.5:
            seen += look()
        wait(0, 6)
        chosen.lock()
        chosen.block(np.ones(BLOCK, np.float32))
        seen += look()
        speak(chosen)
    assert seen == 500
    voice = np.concatenate(heard)
    assert len(voice) >= RATE
    assert voice.min() > 0
