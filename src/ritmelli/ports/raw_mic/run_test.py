from threading import Thread
from time import sleep
from typing import Any
from unittest import mock

import numpy as np
import pytest

from ritmelli.audio.raw_voice.gate import RawBlock
from ritmelli.audio.raw_voice.gate_test import DISCARD, HOLD, LOOK_S
from ritmelli.audio.ring import Layout, Ring
from ritmelli.audio.ring_test import text as text
from ritmelli.ports.raw_mic import run, windows_mute
from ritmelli.ports.raw_mic.tuning import RAW_KEEP_S, RAW_LOOK_S, RAW_TRY_S
from ritmelli.ports.raw_mic.windows_mute import TargetRead, WindowsMute
from ritmelli.ports.raw_mic.windows_mute_test import SlowRead
from ritmelli.ports.shared_memory.filter_ring_test import TARGET, Filter


class Pc(Filter):
    """The filter, the app and Windows, by a clock whose steps floats hold."""

    def __init__(self, layout: Layout) -> None:
        memory = np.zeros(layout.size, np.uint8)
        super().__init__(layout, memory)
        self.record["pista_reservado"] = 7
        self.now, self.turn = 1000.0, 0
        self.muted = mock.Mock(return_value=False)
        self.mute_of = mock.Mock(return_value=self.muted)
        self.windows = WindowsMute(self.mute_of)
        self.opens, self.closes = mock.Mock(), mock.Mock()
        self.opens.side_effect = lambda: (Ring(memory, layout, self.ms), self.closes)
        self.mic = run.RawMic(self.opens, self.windows)
        self.held: TargetRead | None = None
        self.said, self.heard = dict[int, float](), list[tuple[float, RawBlock]]()

    def ms(self) -> int:
        return int(self.now * 1000)

    def hear(self) -> None:
        self.held = self.windows.turn(self.held)

    def run(
        self, seconds: float, *, every: int = 1, hears: bool = True, takes: bool = True
    ) -> None:
        for _ in range(int(np.ceil(seconds / LOOK_S))):
            self.now, self.turn = self.now + LOOK_S, self.turn + 1
            self.record["batida_app"] = self.ms()
            if self.turn % every == 0:
                self.said[self.written()] = self.now
                self.say(int(self.record["voz_taxa"][0] * every * LOOK_S), self.ms())
                self.record["voz_batida"] = self.ms()
            if hears and self.turn % 6 == 0:
                self.hear()
            self.mic.look()
            if takes:
                self.heard += [(self.now, block) for block in self.mic.take()]

    def voice(self) -> tuple[int, list[float]]:
        """What was heard since the last call, each block held as long as the others."""
        heard, self.heard = self.heard, []
        held = {now - self.said[int(block.pcm[0])] for now, block in heard}
        assert held == {HOLD * LOOK_S}
        return whole([block for _, block in heard])

    def waiting(self) -> int:
        """The generation of a voice, once a late look left several blocks waiting."""
        self.mic.allow(True)
        self.run(1)
        generation, self.now = self.voice()[0], self.now + 2 * LOOK_S
        self.run(0.1, takes=False)
        return generation

    def left(self) -> tuple[str | None, int]:
        return self.mic.blocked, len(self.mic.take())


def whole(blocks: list[RawBlock]) -> tuple[int, list[float]]:
    """The one generation of the blocks and their frames, with none missing."""
    [(generation, _)] = {(b.generation, b.start - int(b.pcm[0])) for b in blocks}
    frames = np.concatenate([block.pcm for block in blocks])
    assert (np.diff(frames) == 1).all()
    return generation, frames.tolist()


@pytest.fixture
def pc(monkeypatch: pytest.MonkeyPatch, text: str) -> Pc:
    made = Pc(Layout.parse(text))
    for each in (run, windows_mute):
        monkeypatch.setattr(each, "perf_counter", lambda: made.now)
    return made


def test_the_voice_of_each_microphone_comes_out_whole_once_it_was_held(pc: Pc) -> None:
    pc.mic.allow(True)
    for turn, (target, rate, every) in enumerate(((TARGET, 48000, 1), (9, 44100, 10))):
        pc.plug(target, rate)
        plugged = pc.written()
        pc.run(3, every=every)
        block = pc.heard[0][1]
        generation, frames = pc.voice()
        assert (generation, block.start, block.rate) == (turn + 1, 0, rate)
        assert plugged + DISCARD * LOOK_S * rate <= frames[0] < frames[-1] - 2 * rate
    assert pc.mute_of.call_args_list == [mock.call(TARGET), mock.call(9)]


def test_a_call_that_mutes_drops_what_waits_though_it_unmutes_at_once(pc: Pc) -> None:
    for pc.muted.return_value in (True, False):
        pc.run(1)
        assert (pc.heard, pc.mic.blocked) == ([], "call_mute")
    generation = pc.waiting()
    pc.mic.allow(True)
    pc.run(LOOK_S, takes=False)
    assert (pc.left(), pc.waiting()) == ((None, 16), generation)
    for on in (False, True, False, True):
        pc.mic.allow(on)
    assert pc.left() == ("call_mute", 0)
    muted = pc.written()
    pc.run(1)
    pc.mic.allow(True)
    again, frames = pc.voice()
    assert (again, pc.mic.blocked) == (generation + 1, None)
    assert frames[0] >= muted + DISCARD * LOOK_S * 48000
    pc.mic.allow(False)
    pc.run(1)
    assert (pc.heard, pc.mic.blocked) == ([], "call_mute")


def test_what_nobody_takes_goes_after_a_while_or_with_its_origin(pc: Pc) -> None:
    changes = {"pista_reservado": 9, "voz_taxa": 44100, "voz_dono": 5, "dono": 3}
    for name, value in changes.items():
        pc.waiting()
        (pc.record["leitor"] if name == "dono" else pc.record)[name] = value
        pc.run(LOOK_S, takes=False)
        assert pc.left() == (None, 0)
    pc.waiting()
    whole([*pc.mic.take()])
    until = pc.now + LOOK_S + RAW_KEEP_S
    while pc.mic.blocked is None and pc.now <= until:
        pc.run(LOOK_S, takes=False)
    assert (pc.now > until, *pc.left()) == (True, "late", 0)
    assert RAW_TRY_S < RAW_KEEP_S < 2


def test_nobody_takes_or_closes_in_the_middle_of_a_look_that_finds_no_ring(
    pc: Pc, recorded: list[dict[str, Any]]
) -> None:
    calls, waited = (pc.mic.take, pc.mic.close, lambda: pc.mic.blocked), list[bool]()
    threads = [Thread(target=call) for call in (*calls, lambda: pc.mic.allow(True))]

    def opens() -> None:
        pc.opens.side_effect = [None]
        for each in threads:
            each.start()
        sleep(0.1)
        waited.extend(each.is_alive() for each in threads)

    pc.opens.side_effect = opens
    pc.run(LOOK_S, takes=False)
    for each in threads:
        each.join()
    pc.mic.allow(False)
    assert (waited, pc.mic.blocked, recorded) == ([True] * 4, "no_filter", [])


def test_nothing_said_after_windows_mutes_leaves_though_its_read_hangs(pc: Pc) -> None:
    def hangs() -> bool:
        pc.run(0.5, hears=False)
        return True

    generation = pc.waiting()
    for pc.muted.return_value in (True, False):
        pc.hear()
    pc.run(LOOK_S, takes=False)
    assert pc.left() == ("windows_mute", 0)
    pc.run(1)
    muted, pc.muted.side_effect = pc.written(), hangs
    pc.hear()
    again, frames = pc.voice()
    assert (again, pc.mic.blocked) == (generation + 1, "windows_mute")
    assert frames[-1] < muted
    pc.mute_of.return_value = None
    pc.plug(9, 44100)
    pc.run(1)
    assert (pc.heard, pc.mic.blocked) == ([], "unknown_mic")


def test_a_ring_that_is_refused_or_breaks_is_let_go_and_opened_again(
    pc: Pc, recorded: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    pc.record["versao"] += 1
    pc.run(4 * (RAW_TRY_S + LOOK_S))
    assert (pc.mic.blocked, pc.opens.call_count) == ("no_filter", 5)
    assert [each["where"] for each in recorded] == ["look"]
    pc.record["versao"] -= 1
    pc.run(RAW_TRY_S)
    generation = pc.waiting()
    with mock.patch.object(Ring, "raw_voice", side_effect=Exception("a broken ring")):
        pc.run(LOOK_S, takes=False)
        assert pc.left() == ("no_filter", 0)
        asked = pc.muted.call_count
        pc.run(2 * RAW_TRY_S)
        assert pc.muted.call_count == asked
    assert (pc.opens.call_count, pc.closes.call_count, len(recorded)) == (8, 3, 2)
    pc.run(RAW_TRY_S)
    assert pc.waiting() == generation + 1
    read, leave, alive = SlowRead(), SlowRead(0.3), list[bool]()
    pc.mic.look = looks = mock.Mock(wraps=pc.mic.look)
    monkeypatch.setattr(run, "sound_thread", lambda: leave)
    pc.closes.side_effect = lambda: alive.append(leave.thread.is_alive())
    pc.muted.side_effect = read
    pc.mic.listen()
    assert read.asked.wait(5)
    pc.mic.close()
    assert (alive, read.thread.is_alive()) == ([False], False)
    assert (pc.left(), pc.closes.call_count) == (("no_filter", 0), 4)
    assert looks.call_count < 2 / RAW_LOOK_S
