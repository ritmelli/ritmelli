import math
import threading
import time
from itertools import count
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from ritmelli.audio.dried import Dried
from ritmelli.audio.feeder import Feed
from ritmelli.audio.feeder_test import Tape, opener
from ritmelli.audio.lap_test import Fake, Opener, no_dll
from ritmelli.audio.messages import BLOCK, DryOut, Load, MicRate, Preset, Started
from ritmelli.audio.ring import Lap
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Metered, Sound
from ritmelli.audio.sound_test import Heard, Realtime, drawer, reading
from ritmelli.audio.sound_tuning_test import broken
from ritmelli.audio.tuning import DRIED_WINDOW_S

type Told = list[dict[str, Any]]

BEGAN = 100.0
SECRET = "C:\\Users\\fulano\\Music\\Nome Secreto.m4a"
LATE_S = 0.03


def dry(
    second: float, lap_ms: float, state: str = "playing", readers: int = 1
) -> DryOut:
    return DryOut(BEGAN + second, lap_ms, state, readers, -20.0)


def laps_told(recorded: Told) -> list[tuple[float, float | None]]:
    numbers = [each["numbers"] for each in recorded]
    return [(each["lap_seconds"], each.get("more")) for each in numbers]


def test_only_a_lap_past_20_ms_with_music_playing_is_told(recorded: Told) -> None:
    for state in ("silent", "loading", "paused"):
        Dried().add(dry(0.0, 150.0, state))
    for lap_ms in (3.0, 20.0):
        Dried().add(dry(0.0, lap_ms))
    assert recorded == []
    for state in ("playing", "planning", "overlap"):
        Dried().add(dry(0.0, 21.0, state, 2))
    assert [(each["kind"], each["opens"], each["code"]) for each in recorded] == [
        ("health", False, "sound.dried")
    ] * 3
    assert [each["numbers"] for each in recorded] == [
        {"lap_seconds": 0.021, "readers": 2, "in_a_transition": transition}
        for transition in (False, True, True)
    ]


def test_the_others_of_a_minute_are_one_line_with_the_numbers_of_the_worst(
    recorded: Told,
) -> None:
    dried = Dried()
    dried.add(dry(0.0, 21.0))
    dried.add(dry(5.0, 30.0))
    dried.add(dry(10.0, 656.0, "overlap", 2))
    dried.add(dry(20.0, 25.0))
    dried.tell(math.inf)
    worst = {"lap_seconds": 0.656, "readers": 2, "in_a_transition": True}
    assert [each["numbers"] for each in recorded] == [
        {"lap_seconds": 0.021, "readers": 1, "in_a_transition": False},
        {**worst, "over": 1, "more": 3},
    ]


def test_30_dry_outs_and_silence_end_the_minute_and_a_later_one_starts_another(
    recorded: Told,
) -> None:
    dried, lines = Dried(), list[int]()
    for second in range(2 * int(DRIED_WINDOW_S)):
        if second < 30:
            dried.add(dry(second, 21.0))
        dried.tell(BEGAN + second)
        lines.append(len(recorded))
    assert (lines.index(1), lines.index(2), lines[-1]) == (0, 60, 2)
    later = 2 * DRIED_WINDOW_S
    dried.add(dry(later, 35.0))
    dried.add(dry(later + 9.0, 45.0))
    dried.tell(BEGAN + later + DRIED_WINDOW_S - 0.02)
    assert len(recorded) == 3
    dried.add(dry(later + DRIED_WINDOW_S + 0.01, 70.0))
    dried.tell(math.inf)
    assert laps_told(recorded) == [
        (0.021, None),
        (0.021, 29),
        (0.035, None),
        (0.045, 1),
        (0.07, None),
    ]


def test_a_sound_that_stops_within_the_minute_tells_its_others(
    text: str, recorded: Told
) -> None:
    heard = Heard()

    def slow(_app: bytes) -> str:
        time.sleep(LATE_S + 0.01)
        return "missing"

    def stalled(least: int) -> bool:
        laps = [
            event.lap_ms
            for event, _ in heard
            if isinstance(event, DryOut) and event.state == "playing"
        ]
        return sum(lap_ms >= LATE_S * 1000 for lap_ms in laps) >= least

    tape = opener(Tape(np.full((3000 * BLOCK, 2), 0.5, np.float32), None))
    ring = reading(text, 0)[0]
    sound = Sound(ring, slow, tape, drawer(), 12000, Realtime(), heard, None, None)
    sound.start()
    sound.feed(0, Feed(1, SECRET, 0.0, False, False))
    sound.send(Load(7, 0, 1, 0.0))
    assert heard.wait(Started, 1)
    for stalls in (1, 2):
        sound.send(Preset(7 + stalls, b"", b"app"))
        with heard.changed:
            assert heard.changed.wait_for(lambda least=stalls: stalled(least), 1)
    assert len(recorded) == 1
    sound.stop()
    others = recorded[1]["numbers"]
    names = ["lap_seconds", "readers", "in_a_transition", "over", "more"]
    assert [*others] == names and others["lap_seconds"] >= LATE_S
    assert "Secreto" not in str(recorded)


def test_a_lap_still_running_as_the_minute_ends_is_in_its_last_line(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    ends, ring, rounds = BEGAN + DRIED_WINDOW_S, Fake(5), count(1)
    now, ring.lost = [ends - 0.05], True
    held, let_go, closed = threading.Event(), threading.Event(), threading.Event()

    def slow(_app: bytes) -> str:
        now[0] = ends + 0.01
        held.set()
        let_go.wait(1)
        now[0] = ends + 0.02
        ring.lost, ring.waiting = False, 0
        return "missing"

    class Watched(Lap):
        def __init__(self, *parts: Any) -> None:
            super().__init__(*parts)
            self._state = lambda: "playing"
            self._outbox.extend([dry(0.0, 35.0), dry(9.0, 45.0)])

        @property
        def began(self) -> float:
            held_round = next(rounds) if held.is_set() else 0
            if held_round == 2:
                let_go.set()
                while super().began < ends:
                    time.sleep(0.001)
            if held_round == 3:
                closed.set()
            return super().began

    clock = SimpleNamespace(perf_counter=lambda: now[0], sleep=time.sleep)
    monkeypatch.setattr("ritmelli.audio.ring.time", clock)
    monkeypatch.setattr("ritmelli.audio.sound.time", clock)
    monkeypatch.setattr("ritmelli.audio.sound.Lap", Watched)
    ports = Opener(ring), slow, opener(), drawer(), 12000, Realtime()
    sound = Sound(*ports, Heard(), None, None)
    sound.send(Preset(8, b"", b"app"))
    sound.start()
    closed.wait(1)
    told = laps_told(recorded)
    sound.stop()
    assert told == [(0.035, None), (pytest.approx(0.07), 2)]


def test_a_dry_out_queued_after_the_pump_ended_is_in_the_last_line(
    recorded: Told, monkeypatch: pytest.MonkeyPatch
) -> None:
    mixers, heard = list[Metered](), Heard()

    def metered(*parts: Any) -> Metered:
        mixers.append(Metered(*parts))
        return mixers[0]

    def last_lap(*_: object) -> None:
        assert heard.wait(DryOut, 1)
        for thread in threading.enumerate():
            if thread.name == "ritmelli-pump":
                thread.join(1)
        mixers[0].outbox.extend([MicRate(48000), dry(9.0, 50.0)])

    monkeypatch.setattr("ritmelli.audio.sound.Metered", metered)
    monkeypatch.setattr("ritmelli.audio.sound.loop", last_lap)
    ports = broken, no_dll, opener(), drawer(), 12000, Realtime()
    sound = Sound(*ports, heard, None, None)
    sound.start()
    mixers[0].outbox.append(dry(0.0, 32.0))
    assert heard.wait(DryOut, 1)
    sound.stop()
    assert laps_told(recorded) == [(0.032, None), (0.05, 1)]
    assert [event for event, _ in heard] == [dry(0.0, 32.0)]
