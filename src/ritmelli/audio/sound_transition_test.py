import threading
from collections.abc import Callable
from dataclasses import replace
from typing import override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio import messages
from ritmelli.audio.a_to_b_test import Clocked, Told, next_track, rigged, started
from ritmelli.audio.beat.downbeat import Downbeat
from ritmelli.audio.core.deck_test import block
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder import Feed, Kept
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Sound
from ritmelli.audio.transition.handover import Handover
from ritmelli.audio.transition.planner import VOLUME, Planned, plan
from ritmelli.audio.transition.planner_test import volume
from ritmelli.audio.transition.render import Bend, Draft, unstretched


class Stalled(Clocked):
    def __init__(self, sound: Sound) -> None:
        super().__init__(sound)
        self.go = threading.Event()

    @override
    def headphones(self, block: NDArray[np.float32]) -> None:
        super().headphones(block)
        if self.heard[-1][0] < 30.0:
            self.go.wait(1)


class StalledFrom(Clocked):
    def __init__(self, sound: Sound, seconds: float) -> None:
        super().__init__(sound)
        self.seconds = seconds
        self.there, self.go = threading.Event(), threading.Event()

    @override
    def headphones(self, block: NDArray[np.float32]) -> None:
        super().headphones(block)
        if self.heard[-1][0] >= self.seconds:
            self.there.set()
            self.go.wait(1)


class Person(Told):
    def __init__(self) -> None:
        super().__init__()
        self.sound: Sound | None = None

    @override
    def __call__(self, said: object) -> None:
        if isinstance(said, messages.HandedOver) and self.sound is not None:
            self.sound.feed(0, Feed(3, "c.webm", 0.0, False, False))
            self.sound.send(messages.Load(7, 0, 3, 0.0))
        super().__call__(said)


def test_a_load_of_the_outgoing_deck_in_the_overlap_lets_b_go_and_frees_its_deck(
    text: str,
) -> None:
    told, a = Person(), Tape(music(*[0.25] * 400), None)
    b, c = Tape(music(*[0.25] * 3000), None), Tape(music(*[0.25] * 400), None)
    d = Tape(music(*[0.25] * 100), None)
    with rigged(text, told, opener(a, b, c, d)) as (sound, _):
        told.sound = sound
        stalled = Stalled(sound)
        sound.use(stalled, 0)
        sound.prepare(next_track(2, "b.webm"), (None, None), told, None)
        [planned] = told.wait(Planned)
        sound.arm(started(planned, 2))
        sound.send(messages.Continue(6, 0))
        assert told.wait(messages.HandedOver)
        stalled.go.set()
        assert b.closed.wait(1) and len(told.wait(messages.Released, 2)) == 2
        sound.prepare(next_track(4, "d.webm"), (None, None), told, None)
        assert len(told.wait(Planned, 2)) == 2


def test_a_plan_that_raises_answers_failed_and_the_planner_answers_the_next(
    text: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    told, fell = Told(), [ArithmeticError("the plan fell")]

    def falls(
        out: Kept,
        out_db: float,
        into: Kept,
        in_db: float,
        splice: Splice,
        gen: int,
        now: Callable[[], float],
        bend: Callable[..., bool],
        downbeat: Downbeat | None,
    ) -> Planned | Plan:
        if fell:
            raise fell.pop()
        return plan(out, out_db, into, in_db, splice, gen, now, bend, downbeat)

    monkeypatch.setattr("ritmelli.audio.sound.plan", falls)
    a = Tape(music(*[0.25] * 400), None)
    b, c = (Tape(music(*[0.25] * 100), None) for _ in range(2))
    with rigged(text, told, opener(a, b, c)) as (sound, _):
        sound.prepare(next_track(2, "b.webm"), (None, None), told, None)
        assert told.wait(Plan)
        sound.prepare(next_track(3, "c.webm"), (None, None), told, None)
        assert told.wait(Planned)
    assert told.of(Plan) == [replace(VOLUME, reason="failed")]
    assert "ArithmeticError: the plan fell" in capsys.readouterr().err


def test_a_volume_plan_1_s_past_its_handover_crosses_at_the_first_block_it_still_can(
    text: str,
) -> None:
    told, a = Told(), Tape(music(*[0.25] * 100, *[0.0625] * 170), None)
    b, c = (Tape(music(*[0.25] * 500), None) for _ in range(2))
    with rigged(text, told, opener(a, b, c)) as (sound, _):
        sound.prepare(next_track(2, "b.webm"), (None, None), told, None)
        [in_time] = told.wait(Planned)
        sound.drop()
        stalled = StalledFrom(sound, in_time.plan.at + 1.0)
        sound.use(stalled, 0)
        sound.send(messages.Continue(6, 0))
        assert stalled.there.wait(1)
        sound.prepare(next_track(3, "c.webm"), (None, None), told, None)
        [_, late] = told.wait(Planned, 2)
        sound.arm(started(late, 3))
        stalled.go.set()
        assert told.wait(messages.SpliceDone)
    [handed] = told.of(messages.HandedOver)
    seconds, levels = zip(*stalled.heard, strict=True)
    [turn] = [n for n in range(1, len(seconds)) if seconds[n] < seconds[n - 1]]
    assert (in_time.at_block, in_time.plan.at, late.at_block) == (86, 60.86, 201)
    assert (seconds[turn - 1], handed.out_seconds) == (late.plan.at, late.plan.at)
    assert levels[turn - 1 : turn + 1] == pytest.approx([0.0625] * 2, abs=1e-3)


def bending(
    monkeypatch: pytest.MonkeyPatch,
    first: int,
    meanwhile: Callable[[], None],
    level: float = 0.5,
    step: float = 5 / 512,
) -> None:
    labels = [60 + first / 100 + n * step for n in range(100)]
    beat = replace(volume(labels[50], 0.0, 0.25), beat=True)
    bend = Bend(first, [block(level)] * 100, labels)

    def drafted(out: Kept, into: Kept, *_: object) -> Draft:
        meanwhile()
        coming = unstretched(into, 0, 25, 0)
        return Draft(Handover(labels[50], 0, 0), *coming, 2400, 2400, beat, None, bend)

    monkeypatch.setattr("ritmelli.audio.transition.planner.on_beat", drafted)


def bend_from(
    text: str, monkeypatch: pytest.MonkeyPatch, first: int
) -> tuple[Planned, messages.HandedOver, list[tuple[float, float]]]:
    told = Told()
    bending(monkeypatch, first, lambda: None)
    a, b = Tape(music(*[0.25] * 400), None), Tape(music(*[0.25] * 100), None)
    with rigged(text, told, opener(a, b)) as (sound, device):
        sound.prepare(next_track(2, "b.webm"), (None, None), told, None)
        [planned] = told.wait(Planned)
        sound.arm(started(planned, 2))
        sound.send(messages.Continue(6, 0))
        assert told.wait(messages.SpliceDone)
    [handed], heard = told.of(messages.HandedOver), device.heard
    turn = next(n for n in range(1, len(heard)) if heard[n][0] < heard[n - 1][0])
    return planned, handed, heard[:turn]


def test_the_bend_of_a_plan_plays_on_the_deck_on_air_at_the_seconds_of_its_labels(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    planned, handed, heard = bend_from(text, monkeypatch, 300)
    bent = [seconds for seconds, level in heard if level > 0.4]
    after = [63.01 + n * 5 / 512 for n in range(50)]
    assert (planned.at_block, bent) == (350, pytest.approx(after))
    assert handed.out_seconds == pytest.approx(after[-1])


def test_a_drop_and_a_prepare_in_a_pause_let_b_go_and_a_plays_the_new_bend(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told, a = Told(), Tape(music(*[0.25] * 202), None)
    b, c = (Tape(music(*[0.25] * 100), None) for _ in range(2))
    with rigged(text, told, opener(a, b, c), on_air="https://a") as (sound, device):
        bending(monkeypatch, 100, lambda: None, 0.75, step=0.01021)
        sound.prepare(next_track(2, "b.webm"), (None, None), told, 62.02)
        assert told.wait(Planned)
        sound.arm(started(told.of(Planned)[0], 2))
        sound.drop()
        assert told.wait(messages.SpliceDone)
        assert b.closed.wait(1)
        bending(monkeypatch, 100, lambda: None)
        sound.prepare(next_track(3, "c.webm"), (None, None), told, 62.02)
        [_, planned] = told.wait(Planned, 2)
        sound.send(messages.Continue(6, 0))
        assert told.wait(messages.Ended)
    bent = [seconds for seconds, level in device.heard if level > 0.4]
    after = [61.01 + n * 5 / 512 for n in range(100)]
    assert (planned.at_block, bent) == (150, pytest.approx(after))
    assert max(level for _, level in device.heard) == pytest.approx(0.5)


def test_the_bend_of_a_plan_dropped_while_it_plans_leaves_a_as_it_was(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told = Told()
    a, b = Tape(music(*[0.25] * 400), None), Tape(music(*[0.25] * 100), None)
    with rigged(text, told, opener(a, b)) as (sound, device):
        bending(monkeypatch, 300, sound.drop)
        sound.prepare(next_track(2, "b.webm"), (None, None), told, None)
        assert b.closed.wait(1)
        sound.send(messages.Continue(6, 0))
        assert told.wait(messages.Ended)
    assert max(level for _, level in device.heard) == pytest.approx(0.25)
