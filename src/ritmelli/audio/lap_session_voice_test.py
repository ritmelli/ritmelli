from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

from ritmelli.audio import run
from ritmelli.audio.device import Nothing
from ritmelli.audio.effects import MuteVoice, SendVoicePreset, ShareRawVoice
from ritmelli.audio.feeder_test import opener
from ritmelli.audio.messages import BLOCK, CutVoice
from ritmelli.audio.ring import Lap, Layout, Ring
from ritmelli.audio.ring_test import NOW, Recording, opened
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.ring_voice_by_app_test import Doubled
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer
from ritmelli.kernel import Effect
from ritmelli.kernel.effect import executors

MIC = 25684882
OTHER = 4057
SHARE = ShareRawVoice(True)
MUTE = MuteVoice(True)
UNMUTE = MuteVoice(False)
WRITTEN = ("alvo", "pista_reservado", "batida_app", "sem_voz")


class Bench:
    def __init__(self, text: str, monkeypatch: pytest.MonkeyPatch) -> None:
        _, self.record = opened(text)
        memory, layout = self.record.view(np.uint8), Layout.parse(text)
        laps, self.now = list[Lap](), 0.0
        self.clock: Callable[[], int] = lambda: NOW
        self.in_the_lap: Callable[[], Any] = lambda: None

        def kept(*parts: Any) -> Lap:
            laps.append(Lap(*parts))
            return laps[-1]

        monkeypatch.setattr("ritmelli.audio.sound.Lap", kept)
        self.sound = Sound(
            lambda: (Ring(memory, layout, self.clock), lambda: None),
            lambda _app: self.in_the_lap() or "missing",
            *(opener(), drawer(), 12000, Realtime(), Heard(), None, None),
        )
        run.attach(self.sound, lambda _event: None, lambda _path, _done: lambda: None)
        self.executors, [self.lap] = executors("run", ("ritmelli.audio",)), laps

    def after(self, *effects: Effect, target: int = MIC) -> int:
        self.sound.use(Nothing(), target)
        for effect in effects:
            self.executors[type(effect)].run(effect, lambda _event: None)
        self.now += 0.25
        self.lap.run(self.now)
        return int(self.record["pista_reservado"][0])

    def after_in_the_lap(self, act: Callable[[], None]) -> int:
        self.after(SendVoicePreset(b"", b"app"))
        self.in_the_lap = act
        return self.after()

    def reopened(self, inside: int, *effects: Effect) -> int:
        self.after(SendVoicePreset(bytes(self.record["preset"].size + 1), b""))
        assert self.writes(self.after) == [("alvo", MIC)]
        self.record["pista_reservado"] = inside
        self.now += 1
        return self.after(*effects)

    def writes(self, act: Callable[[], object]) -> list[tuple[str, int]]:
        names = {self.record[name].ctypes.data: name for name in WRITTEN}
        Recording.writes.clear()
        act()
        return [(names[at], int(value)) for at, value in Recording.writes]


@pytest.fixture
def bench(text: str, monkeypatch: pytest.MonkeyPatch) -> Bench:
    return Bench(text, monkeypatch)


def test_each_closing_changes_the_permission_and_it_starts_at_0(bench: Bench) -> None:
    after, stop = bench.after, ShareRawVoice(False)
    assert [after(), after(UNMUTE), after(SHARE), after(SHARE, UNMUTE)] == [0, 0, 1, 1]
    assert [after(MUTE), after(UNMUTE), after(MUTE, UNMUTE)] == [0, 2, 3]
    assert [after(stop, stop), after(MUTE, SHARE), after(UNMUTE)] == [0, 0, 4]
    assert [after(stop, SHARE), after(MUTE, stop, SHARE, UNMUTE)] == [5, 6]
    assert bench.lap.sharing == (True, False, 8)


def test_an_effect_in_the_filter_or_the_app_keeps_the_permission(bench: Bench) -> None:
    bench.in_the_lap = Doubled
    for error in (0, 1):
        bench.after(SHARE, SendVoicePreset(b"fx", b"app"))
        bench.after()
        bench.record["preset_feito"] = bench.record["preset_seq"]
        bench.record["preset_erro"] = error
        assert [bench.after(), bench.after()] == [1, 1]
        assert int(bench.record["sem_voz"][0]) == error


def test_another_microphone_changes_the_permission_and_none_is_0(bench: Bench) -> None:
    assert [bench.after(SHARE, target=t) for t in (OTHER, MIC, 0, MIC)] == [1, 2, 0, 3]
    assert bench.after_in_the_lap(lambda: bench.sound.use(Nothing(), OTHER)) == 3
    assert (int(bench.record["alvo"][0]), bench.after(target=OTHER)) == (MIC, 4)


def test_no_number_comes_back_past_the_last_or_on_a_ring_reopened(bench: Bench) -> None:
    bench.record["pista_reservado"] = 0xFFFFFFFE
    assert [bench.after(SHARE), bench.after(MUTE, UNMUTE)] == [0xFFFFFFFF, 1]
    assert [bench.reopened(n) for n in (1, 50, 7, 0, 0xFFFFFFFF)] == [2, 51, 52, 53, 1]
    assert [bench.reopened(n, MUTE) for n in (60, 70)] == [0, 0]
    assert bench.reopened(0, UNMUTE) == 71


def test_the_permission_is_fresh_and_goes_before_the_heartbeat(bench: Bench) -> None:
    beat = [("batida_app", NOW), ("sem_voz", 0)]
    shared = bench.writes(lambda: bench.after(SHARE))
    assert shared == [("alvo", MIC), ("pista_reservado", 1), *beat]
    assert bench.after_in_the_lap(lambda: bench.sound.send(CutVoice(True))) == 0
    assert bench.writes(bench.lap.close) == [("pista_reservado", 0), *beat, ("alvo", 0)]


def test_a_stalled_filter_delays_only_the_voice_back_after_a_mute(bench: Bench) -> None:
    reader, cut = bench.record["leitor"][0][:1], bench.record["sem_voz"]
    reader["dono"], reader["ep"], reader["batida"] = 1, MIC, NOW
    bench.record["escrito"] = 3 * BLOCK
    assert [bench.after(SHARE), int(cut[0])] == [1, 0]
    assert [bench.after(MUTE), int(cut[0])] == [0, 1]
    assert [bench.after(), int(cut[0])] == [0, 1]
    reader["dono"] = 0
    assert [bench.after(), bench.after(), int(cut[0])] == [0, 0, 1]
    reader["dono"] = 1
    assert [bench.after(UNMUTE), bench.after(), int(cut[0])] == [2, 2, 1]
    reader["dono"] = 0
    assert [bench.after(), bench.after(), int(cut[0])] == [2, 2, 0]
