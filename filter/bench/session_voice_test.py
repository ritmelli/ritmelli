import json
import math
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from functools import partial
from itertools import count
from pathlib import Path
from random import Random
from threading import Event, Thread

import numpy as np
import pytest
from bench import Bench, clock
from filter_test import ANOTHER, MICROPHONE, Open
from filter_test import layout as layout
from filter_test import name as name
from filter_test import now as now
from filter_test import opened as opened
from numpy.typing import NDArray

from ritmelli.audio.device import Nothing
from ritmelli.audio.feeder_test import opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.messages import BLOCK, RATE, AudioCommand, CutVoice, ShareVoice
from ritmelli.audio.raw_voice import gate
from ritmelli.audio.ring import Layout, target_of
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import drawer
from ritmelli.ports.raw_mic.run import RawMic
from ritmelli.ports.realtime.run import sound_thread
from ritmelli.ports.shared_memory.filter_ring import opened_ring

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a Windows DLL")


class Program:
    """A program on a microphone. What is said n / RATE seconds after the session began
    is worth n, or -n with a `sign` of -1. A block gets to the filter `late` seconds
    after its end. With a `stall`, the next one waits at least that many seconds."""

    def __init__(self, bench: Bench, sign: float, began: float, late: float) -> None:
        self.stall = 0.0
        self._bench, self._sign, self._began, self._late = bench, sign, began, late
        self._closed = Event()
        self._thread = Thread(target=self._run, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._closed.set()
        self._thread.join()
        self._bench.unlock()

    def _run(self) -> None:
        now = int((time.perf_counter() - self._began) * RATE)
        for first in count(now + 1, BLOCK):
            due = self._began + (first + BLOCK) / RATE + self._late
            stall, self.stall = self.stall, 0.0
            if self._closed.wait(max(stall, due - time.perf_counter())):
                return
            said = self._sign * np.arange(first, first + BLOCK)
            self._bench.block(said.astype(np.float32))


class Headphones(Nothing):
    """They hold the sound thread for `stall` seconds in the middle of a lap."""

    stall = 0.0

    def voice(self) -> None:
        stall, self.stall = self.stall, 0.0
        time.sleep(stall)


class Session:
    """The sound of the app and the reader of the raw voice on one ring, with what came
    out. `_allowed` has the sign of the voice that may leave from each instant on."""

    def __init__(self, opened: Open, sound: Sound, raw: RawMic) -> None:
        self.raw, self.headphones = raw, Headphones()
        self._opened, self._sound = opened, sound
        self._programs = list[Program]()
        self._heard = list[NDArray[np.float32]]()
        self._allowed = [(-math.inf, 0)]
        self._began, self._sign, self._draw = time.perf_counter(), 0, Random(1)

    def open(self, microphone: str | None, late: float = 0.0) -> Program:
        _, bench = self._opened(microphone)
        sign = 1 if microphone == MICROPHONE else -1
        self._programs.append(Program(bench, sign, self._began, late))
        return self._programs[-1]

    def share(self) -> None:
        self.choose(MICROPHONE)
        self._sound.start()
        self.raw.allow(True)
        self._sound.send(ShareVoice(True))

    def choose(self, microphone: str) -> None:
        self._sound.use(self.headphones, target_of(microphone))
        self._sign = 1 if microphone == MICROPHONE else -1
        self._allowed.append((time.perf_counter(), self._sign))

    def forbid(self, command: AudioCommand) -> None:
        self._sound.send(command)
        self._allowed.append((time.perf_counter(), 0))

    def permit(self, command: AudioCommand) -> None:
        self._allowed.append((time.perf_counter(), self._sign))
        self._sound.send(command)

    def hear(self, least: float, most: float = 0.0) -> None:
        """Take what comes out for that long, or for a time drawn up to `most`."""
        drawn = self._draw.uniform(least, most) if most else least
        until = time.perf_counter() + drawn
        while time.perf_counter() < until:
            self._heard += [block.pcm for block in self.raw.take()]
            time.sleep(0.002)

    def until(self, done: Callable[[], bool]) -> None:
        """Hear until it is so. A busy PC shuts the gate more often, so it gets 20 s. One
        that stalls as a permission begins leaves the raw voice area until the next, and
        with it, a ring that a microphone with no id shuts: a mute gives the next."""
        late = time.perf_counter() + 20
        while not done():
            assert time.perf_counter() < late, (self.raw.blocked, self.heard())
            self.hear(0.02)
            if self.raw.blocked == "unknown_mic":
                self.hear(0.2)
                if self.raw.blocked == "unknown_mic":
                    self.forbid(CutVoice(True))
                    self.permit(CutVoice(False))

    def talk(self) -> None:
        """Hear until something said since the last change comes out, and a drawn time
        more. The voice keeps its order, so nothing said before it can still come."""
        self.until(lambda: self._last() >= self._allowed[-1][0])
        self.hear(0.0, 0.3)

    def _last(self) -> float:
        return self._began + abs(self._heard[-1][-1]) / RATE if self._heard else 0.0

    def heard(self) -> tuple[int, int]:
        """How many frames came out of the voice that may leave, and of the rest."""
        pcm = np.concatenate([np.zeros(0), *self._heard])
        instants, signs = map(np.array, zip(*self._allowed, strict=True))
        said = self._began + np.abs(pcm) / RATE
        right = signs[np.searchsorted(instants, said) - 1] == np.sign(pcm)
        return int(right.sum()), int((~right).sum())

    def proves(self) -> None:
        """A second of the voice that may leave comes out, and no other frame does."""
        self.talk()
        self.until(lambda: self.heard()[0] >= RATE)
        assert self.heard()[1] == 0

    def close(self) -> None:
        self.raw.close()
        self._sound.stop()
        for program in self._programs:
            program.close()


@pytest.fixture
def opens(opened: Open) -> Open:
    """Opens the programs of a session. Their voice comes out through the ring here, and
    through the raw voice area in session_voice_area_test.py."""
    return opened


@pytest.fixture
def session(
    opens: Open, layout: Layout, name: str, text: str, tmp_path: Path
) -> Iterator[Session]:
    named = json.dumps(json.loads(text) | {"map": name})
    (tmp_path / "ring.layout.json").write_text(named, "utf-8")
    open_ring = partial(opened_ring, replace(layout, map=name))
    parts = open_ring, no_dll, opener(), drawer(), RATE, sound_thread
    sound = Sound(*parts, lambda _event: None, None, None)
    raw = RawMic.open(tmp_path, lambda _target: lambda: False)
    made = Session(opens, sound, raw)
    clock(-1)
    yield made
    made.close()


def mutes(session: Session, times: int) -> None:
    """One in three lasts a second more, past the time the gate takes to open again."""
    for turn in range(1, times + 1):
        session.talk()
        session.forbid(CutVoice(True))
        session.hear(0.01, 0.4)
        if turn % 3 == 0:
            session.hear(1.0)
        session.permit(CutVoice(False))


@pytest.mark.timeout(60)
@pytest.mark.parametrize("late", [0.0, 0.09, 0.3])
def test_nothing_said_in_a_mute_leaves_and_with_no_hold_and_no_discard_it_does(
    session: Session, late: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    session.open(MICROPHONE, late)
    session.share()
    mutes(session, 3)
    session.proves()
    monkeypatch.setattr(gate, "RAW_HOLD_S", 0.0)
    monkeypatch.setattr(gate, "RAW_DISCARD_S", 0.0)
    for _ in range(40):
        mutes(session, 1)
        if session.heard()[1]:
            return
    pytest.fail("nothing leaks with the gate wide open: this test measures nothing")


@pytest.mark.timeout(60)
def test_a_mute_or_a_stop_undone_before_the_next_lap_lets_nothing_of_it_out(
    session: Session,
) -> None:
    mute = CutVoice(True), CutVoice(False)
    stop = ShareVoice(False), ShareVoice(True)
    session.open(MICROPHONE, 0.02)
    session.share()
    for held, (shut, back) in enumerate((mute, stop), 1):
        session.talk()
        session.forbid(shut)
        until = time.perf_counter() + held / 1000
        while time.perf_counter() < until:
            pass
        session.permit(back)
    session.proves()


@pytest.mark.timeout(60)
def test_after_a_switch_only_the_voice_of_the_new_microphone_leaves(
    session: Session,
) -> None:
    session.open(MICROPHONE, 0.05)
    session.open(ANOTHER, 0.2)
    session.share()
    for microphone in (ANOTHER, MICROPHONE, ANOTHER):
        session.talk()
        session.choose(microphone)
    session.proves()


@pytest.mark.timeout(60)
def test_a_mute_given_while_the_sound_thread_stands_still_lets_nothing_out(
    session: Session,
) -> None:
    session.open(MICROPHONE)
    session.share()
    for given in (0.01, 0.2):
        session.talk()
        session.headphones.stall = 0.3
        session.hear(given)
        session.forbid(CutVoice(True))
        session.hear(0.03, 0.5)
        session.permit(CutVoice(False))
    session.proves()
