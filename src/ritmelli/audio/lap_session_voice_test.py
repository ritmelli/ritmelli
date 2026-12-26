from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

from ritmelli.audio import run
from ritmelli.audio.device import Memory, Nothing
from ritmelli.audio.effects import MuteVoice, SendVoicePreset, ShareRawVoice
from ritmelli.audio.feeder_test import opener
from ritmelli.audio.messages import BLOCK
from ritmelli.audio.ring import Chain, Lap, Layout, Ring, Sharing
from ritmelli.audio.ring_raw_voice_test import MIC, OTHER
from ritmelli.audio.ring_test import NOW, Recording, opened
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.ring_voice_by_app_test import Doubled
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.kernel import Effect
from ritmelli.kernel.effect import executors

SHARE = ShareRawVoice(True)
KEEP = ShareRawVoice(False)
MUTE = MuteVoice(True)
UNMUTE = MuteVoice(False)
IN_THE_APP = SendVoicePreset(b"fx", b"app")
WRITTEN = ("alvo", "pista_reservado", "batida_app", "sem_voz")


class Bench:
    def __init__(self, text: str, monkeypatch: pytest.MonkeyPatch) -> None:
        _, self.record = opened(text)
        memory, layout = self.record.view(np.uint8), Layout.parse(text)
        laps, self.now, self.meanwhile = list[Lap](), 0.0, tuple[Effect, ...]()
        self.plugged: int | None = None
        self.chain: Chain | str = "missing"

        def kept(*parts: Any) -> Lap:
            laps.append(Lap(*parts))
            return laps[-1]

        monkeypatch.setattr("ritmelli.audio.sound.Lap", kept)
        self.sound = Sound(
            lambda: (Ring(memory, layout, lambda: NOW), lambda: None),
            self.chain_of,
            *(opener(), drawer(), 12000, Realtime(), Heard(), None, None),
        )
        self.sound.use(Nothing(), MIC)
        run.attach(self.sound, lambda _event: None, lambda _path, _done: lambda: None)
        self.executors, [self.lap] = executors("run", ("ritmelli.audio",)), laps

    def chain_of(self, _app: bytes) -> Chain | str:
        self.send(*self.meanwhile)
        if self.plugged is not None:
            self.sound.use(Nothing(), self.plugged)
        return self.chain

    def send(self, *effects: Effect) -> None:
        for effect in effects:
            self.executors[type(effect)].run(effect, lambda _event: None)

    def after(self, *effects: Effect) -> int:
        self.send(*effects)
        self.now += 0.25
        self.lap.run(self.now)
        return int(self.record["pista_reservado"][0])

    def answered(self, error: int) -> int:
        self.record["preset_feito"] = self.record["preset_seq"]
        self.record["preset_erro"] = error
        return self.after()

    def fail(self) -> int:
        self.after(SendVoicePreset(bytes(65537), b""))
        return self.after()

    def writes(self, act: Callable[[], object]) -> list[tuple[str, int]]:
        names = {self.record[name].ctypes.data: name for name in WRITTEN}
        Recording.writes.clear()
        act()
        return [(names[at], int(value)) for at, value in Recording.writes]


@pytest.fixture
def bench(text: str, monkeypatch: pytest.MonkeyPatch) -> Bench:
    return Bench(text, monkeypatch)


def test_each_closing_changes_the_permission_and_it_starts_at_0(bench: Bench) -> None:
    after = bench.after
    assert [after(), after(UNMUTE), after(SHARE)] == [0, 0, 1]
    assert [after(SHARE), after(UNMUTE)] == [1, 1]
    assert [after(MUTE), after(MUTE), after(UNMUTE)] == [0, 0, 2]
    assert [after(MUTE, UNMUTE), after(KEEP, SHARE)] == [3, 4]
    assert after(MUTE, KEEP, SHARE, UNMUTE) == 5
    assert after(KEEP, MUTE, UNMUTE, SHARE) == 6
    assert [after(KEEP), after(MUTE, SHARE), after(UNMUTE)] == [0, 0, 7]
    assert bench.lap.sharing == Sharing(on=True, muted=False, closings=10)


def test_an_effect_in_the_filter_or_the_app_keeps_the_permission(bench: Bench) -> None:
    bench.after(SHARE, IN_THE_APP)
    assert [bench.after(), bench.answered(0)] == [1, 1]
    assert int(bench.record["sem_voz"][0]) == 0
    bench.chain = Doubled()
    bench.after(IN_THE_APP)
    assert [bench.after(), bench.answered(1)] == [1, 1]
    assert int(bench.record["sem_voz"][0]) == 1


def test_another_microphone_changes_the_permission_and_none_is_0(bench: Bench) -> None:
    numbers = [bench.after(SHARE)]
    for target in (OTHER, OTHER, 0, OTHER, MIC):
        bench.sound.use(Memory(), target)
        numbers.append(bench.after())
    assert numbers == [1, 2, 2, 0, 3, 4]
    bench.after(IN_THE_APP)
    bench.plugged = OTHER
    written = [(bench.after(), int(bench.record["alvo"][0])) for _ in range(2)]
    assert written == [(4, MIC), (5, OTHER)]


def test_no_number_comes_back_past_the_last_or_on_a_ring_reopened(bench: Bench) -> None:
    bench.record["pista_reservado"] = 0xFFFFFFFE
    assert [bench.after(MUTE, SHARE), bench.after(UNMUTE)] == [0, 0xFFFFFFFF]
    assert [bench.after(MUTE, UNMUTE), bench.after(MUTE)] == [1, 0]
    assert [bench.fail(), bench.after(UNMUTE)] == [0, 0]
    bench.now += 1
    assert bench.after() == 2
    assert bench.writes(bench.fail)[-1] == ("alvo", MIC)
    bench.now += 1
    assert bench.after() == 3

    def reopened(inside: int) -> int:
        bench.fail()
        bench.record["pista_reservado"] = inside
        bench.now += 1
        return bench.after()

    assert [reopened(50), reopened(7)] == [51, 52]
    assert [bench.after(MUTE), reopened(50), bench.after(UNMUTE)] == [0, 0, 53]
    assert [reopened(0xFFFFFFFF), reopened(3)] == [1, 4]


def test_the_permission_is_fresh_and_goes_before_the_heartbeat(bench: Bench) -> None:
    beat = [("batida_app", NOW), ("sem_voz", 0)]
    shared = bench.writes(lambda: bench.after(SHARE, SendVoicePreset(b"", b"app")))
    assert shared == [("alvo", MIC), ("pista_reservado", 1), *beat]
    bench.meanwhile = (MUTE,)
    assert [bench.after(), bench.after(UNMUTE)] == [0, 2]
    closed = bench.writes(bench.lap.close)
    assert closed == [("pista_reservado", 0), *beat, ("alvo", 0)]


def test_a_stalled_filter_delays_the_cut_but_not_the_permission(bench: Bench) -> None:
    reader = bench.record["leitor"][0][:1]
    reader["dono"], reader["ep"], reader["batida"] = 1, MIC, NOW
    bench.record["escrito"] = 3 * BLOCK
    assert [bench.after(SHARE), bench.after(MUTE), bench.after()] == [1, 0, 0]
    assert int(bench.record["sem_voz"][0]) == 0
    assert bench.after(UNMUTE, MUTE, UNMUTE) == 2
    reader["dono"] = 0
    assert [bench.after(MUTE), bench.after()] == [0, 0]
    assert int(bench.record["sem_voz"][0]) == 1
    assert [bench.after(UNMUTE), bench.after()] == [3, 3]
    assert int(bench.record["sem_voz"][0]) == 0
