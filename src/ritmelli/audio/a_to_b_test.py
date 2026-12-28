import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from queue import SimpleQueue
from typing import Any, override

import numpy as np
import pytest
from numpy.typing import NDArray

from ritmelli.audio import messages
from ritmelli.audio.beat.downbeat import Downbeat
from ritmelli.audio.beat.grid import BeatGrid
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.device import Memory
from ritmelli.audio.effects import Plan
from ritmelli.audio.feeder import Feed, Feeder, Kept, OpenDecoder, Reading
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.loudness.meter_test import tone
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.sound import Metered, Prepare, Sound
from ritmelli.audio.sound_test import Realtime, drawer, reading
from ritmelli.audio.transition.levels import second
from ritmelli.audio.transition.planner import Planned, plan
from ritmelli.audio.transition.planner_test import hard
from ritmelli.audio.transition.tuning import LEVELS_MAX
from ritmelli.audio.tuning import AHEAD, NEXT_AHEAD, NEXT_MIN


class Told(list[object]):
    def __init__(self) -> None:
        super().__init__()
        self.changed = threading.Condition()

    def __call__(self, said: object) -> None:
        with self.changed:
            self.append(said)
            self.changed.notify_all()

    def wait[T](self, kind: type[T], count: int = 1) -> list[T]:
        with self.changed:
            self.changed.wait_for(lambda: len(self.of(kind)) >= count)
            return self.of(kind)

    def wait_for_start(self, token: int) -> None:
        with self.changed:
            self.changed.wait_for(
                lambda: any(each.token == token for each in self.of(messages.Started))
            )

    def plans(self, count: int = 1) -> list[Planned]:
        with self.changed:
            self.changed.wait_for(
                lambda: self.of(Plan) or len(self.of(Planned)) >= count
            )
            assert not self.of(Plan)
            return self.of(Planned)

    def of[T](self, kind: type[T]) -> list[T]:
        return [said for said in self if isinstance(said, kind)]


class Gate(Tape):
    def __init__(
        self, audio: NDArray[np.float32], until: int, error: Exception | None = None
    ) -> None:
        super().__init__(audio, error)
        self.until, self.given, self.moved = until, 0, threading.Condition()
        self.blocked = threading.Event()
        self.at_end = threading.Event()

    def allow(self, blocks: int) -> bool:
        with self.moved:
            self.until = blocks
            self.moved.notify_all()
            return self.moved.wait_for(lambda: self.given >= blocks)

    @override
    def read(self, frames: int) -> NDArray[np.float32] | None:
        with self.moved:
            if self.given == self.until:
                self.blocked.set()
            if not len(self._audio):
                self.at_end.set()
            self.moved.wait_for(lambda: self.given < self.until or self.closed.is_set())
            self.given += 1
            self.moved.notify_all()
        return super().read(frames)

    @override
    def close(self) -> None:
        super().close()
        self.allow(0)


class Polls(threading.Condition):
    def __init__(self, monkeypatch: pytest.MonkeyPatch, told: Told) -> None:
        super().__init__()
        self.count, self.idle, self.told, polls = 0, 0, told, self
        self.planner: threading.Condition | None = None

        class Counted(threading.Condition):
            @override
            def wait(self, timeout: float | None = None) -> bool:
                with polls:
                    polls.count += timeout is not None
                    name = threading.current_thread().name
                    if timeout is None and name == "ritmelli-planner":
                        polls.planner = self
                        polls.idle += 1
                    polls.notify_all()
                return super().wait(timeout)

        monkeypatch.setattr("ritmelli.audio.sound.Condition", Counted)

    def rested(self, times: int) -> bool:
        with self:
            return self.wait_for(lambda: self.idle >= times)

    def recheck(self) -> bool:
        planner = self.planner
        assert planner is not None
        with planner:
            again = self.idle + 1
            planner.notify()
        return self.rested(again)

    def quiet(self) -> bool:
        plans = len(self.told.of(Planned) + self.told.of(Plan))
        with self:
            seen = self.count
            self.wait_for(lambda: self.count >= seen + 2)
        return len(self.told.of(Planned) + self.told.of(Plan)) == plans


class Clocked(Memory):
    def __init__(self, sound: Sound) -> None:
        super().__init__()
        self.sound, self.heard = sound, list[tuple[float, float]]()
        self.aired = list[tuple[int, float]]()

    @override
    def headphones(self, block: NDArray[np.float32]) -> None:
        meter = self.sound.meter()
        assert meter is not None
        self.heard.append((meter.seconds, float(block[96, 0])))
        self.aired.append((meter.aired, meter.out_seconds))


def manual_playback(monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    mixers: list[Metered] = []

    def metered(*args: Any) -> Metered:
        mixers.append(Metered(*args))
        return mixers[0]

    def advance(blocks: int) -> None:
        for _ in range(blocks):
            mixers[0].render()

    def no_loop(*_: object) -> None:
        pass

    def flat(*_: object) -> BeatGrid:
        return BeatGrid(100, 0.6, 0.0, False, "weak_beat")

    monkeypatch.setattr("ritmelli.audio.sound.Metered", metered)
    monkeypatch.setattr("ritmelli.audio.sound.loop", no_loop)
    monkeypatch.setattr("ritmelli.audio.sound.PUMP_HZ", 100)
    monkeypatch.setattr("ritmelli.audio.sound.SPLICE_BLOCKS", 25)
    monkeypatch.setattr("ritmelli.audio.sound.STREAM_AHEAD", AHEAD)
    monkeypatch.setattr("ritmelli.audio.transition.beat_plan.measure", flat)
    return advance


def tracks(a: Tape, b: Tape, c: Tape | OSError) -> OpenDecoder:
    files = {"a.webm": opener(a), "b.webm": opener(b), "c.webm": opener(c)}
    return lambda stream, seconds: files[stream](stream, seconds)


@contextmanager
def rigged(
    text: str,
    told: Told,
    opened: OpenDecoder,
    *commands: messages.AudioCommand,
    advance: Callable[[int], None] | None = None,
    engine: type[Sound] = Sound,
    on_air: str = "a.webm",
) -> Generator[tuple[Sound, Clocked]]:
    ring = reading(text, messages.BLOCK)[0]
    sound = engine(ring, no_dll, opened, drawer(), 12000, Realtime(), told, None, None)
    device, before = Clocked(sound), {*threading.enumerate()}
    sound.use(device, 0)
    sound.start()
    new = {*threading.enumerate()} - before
    [planner] = [thread for thread in new if thread.name == "ritmelli-planner"]
    try:
        sound.feed(0, Feed(1, on_air, 60.0, False, False))
        load = messages.Load(1, 0, 1, 60.0, paused=True)
        for command in (messages.MonitorMusic(True, 1.0), load, *commands):
            sound.send(command)
        sound.send(messages.Hold(2, 0))
        if advance is not None:
            advance(1)
        assert told.wait(messages.Held)
        yield sound, device
    finally:
        sound.stop()
    assert not planner.is_alive()


def next_track(generation: int, stream: str) -> Feed:
    return Feed(generation, stream, 0.0, stream.startswith("http"), False)


def started(planned: Planned, generation: int) -> messages.StartTransition:
    at = planned[:2]
    return messages.StartTransition(
        3, 0, 1, 4, generation, *planned[2:5], *at, generation
    )


def test_the_handover_comes_at_its_block_and_the_meter_runs_on_into_b(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told, b = Told(), Gate(tone(3.5, 0.5), 351)
    polls, a = Polls(monkeypatch, told), Gate(music(*[0.25] * 400), 0)
    with rigged(text, told, opener(a, b), messages.DeckGain(0, 6.0)) as (s, device):
        assert a.allow(100)
        s.prepare(next_track(2, "https://b"), (-17.0, None), told)
        assert b.allow(351) and polls.quiet() and a.allow(300) and polls.quiet()
        assert a.allow(401)
        [planned] = told.wait(Planned)
        s.arm(started(planned, 2))
        s.send(messages.NotifyAt(5, 1, 2.0))
        s.send(messages.Continue(6, 0))
        assert told.wait(messages.ReachedMark)
    [handed] = told.of(messages.HandedOver)
    [done] = told.of(messages.SpliceDone)
    [began] = told.of(messages.Started)
    seconds, levels = [s for s, _ in device.heard], [n for _, n in device.heard]
    [turn] = [n for n in range(1, len(seconds)) if seconds[n] < seconds[n - 1]]
    after = [handed.seconds + n / 100 for n in range(140)]
    aired = ({*device.aired[:turn]}, {*device.aired[turn:]})
    assert aired == ({(0, 0.0), (began.frame, 0.0)}, {(handed.frame, 63.75)})
    assert (*planned[:4], round(planned.in_db, 4)) == (375, 345, 25, 0.25, -4.9794)
    assert (seconds[turn - 1], handed.out_seconds, done.whole) == (63.75, 63.75, True)
    assert seconds[turn : turn + 140] == pytest.approx(after)
    assert levels[turn - 1 : turn + 1] == pytest.approx([0.25 * 10 ** (6 / 20)] * 2)
    assert told.of(messages.Released) == [messages.Released("a.webm")]


@pytest.mark.parametrize("auto_off", [True, False])
def test_b_is_kept_to_75_s_or_to_1000_blocks_with_a_ended_under_20_s_ahead(
    text: str, monkeypatch: pytest.MonkeyPatch, auto_off: bool
) -> None:
    enough = int(NEXT_AHEAD if auto_off else NEXT_MIN)
    decisions = SimpleQueue[tuple[int, float, bool]]()
    planned_blocks: list[int] = []

    class Observed(Sound):
        @override
        def _enough(self, out: Kept, into: Kept) -> bool:
            ready = super()._enough(out, into)
            left = second(out, len(out.blocks)) - self._mixer.seconds
            decisions.put((len(into.blocks), round(left, 2), ready))
            return ready

        @override
        def _planned(
            self, prepare: Prepare, feeder: Feeder, out: Kept, into: Kept
        ) -> Planned | Plan:
            planned_blocks.append(len(into.blocks))
            return super()._planned(prepare, feeder, out, into)

    def buffered(*args: Any) -> Reading:
        decoded = Reading(*args)
        decoded.count = {1: 1999, 2: enough - 2}.get(decoded.feed.generation, 0)
        decoded.waiting.extend([music(0.25)] * decoded.count)
        return decoded

    monkeypatch.setattr("ritmelli.audio.feeder.Reading", buffered)
    advance = manual_playback(monkeypatch)
    told, commands = Told(), [messages.AutoGain(False)] * auto_off
    polls, a = Polls(monkeypatch, told), Gate(music(0.25), 2)
    b, gone = Gate(music(0.25, 0.25), 0), OSError("the file of c is gone")
    with rigged(
        text, told, tracks(a, b, gone), *commands, advance=advance, engine=Observed
    ) as (sound, _):
        sound.prepare(next_track(2, "b.webm"), (-17.0, -17.0), told)
        assert a.allow(2)
        if not auto_off:
            sound.send(messages.Continue(6, 0))
            advance(1)
            assert told.wait(messages.Started)
        assert b.allow(1)
        assert decisions.get() == (enough - 1, 20.0 if auto_off else 19.99, False)
        assert b.allow(2)
        [planned] = told.plans()
        assert planned_blocks == [enough]
        sound.prepare(next_track(3, "c.webm"), (None, None), told)
        assert polls.quiet()
    in_db, reason = (0.0, "unsteady_end") if auto_off else (6.0, "short_start")
    assert planned == Planned(
        1975, 1945, 25, 0.25, in_db, hard(79.75, 0.0, reason), 80.0
    )
    assert (told.of(Planned), None in told) == ([planned], False)
    assert NEXT_AHEAD < LEVELS_MAX


def test_a_drop_lets_b_go_and_a_drop_in_the_middle_of_a_plan_leaves_it_unanswered(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told, b = Told(), Gate(music(*[0.25] * 100), 10)
    polls, a = Polls(monkeypatch, told), Tape(music(*[0.25] * 400), None)
    c, d, e = (Tape(music(*[0.0] * k, *[0.25] * 99), None) for k in range(3))
    with rigged(text, told, opener(a, b, c, d, e)) as (sound, _):

        def meanwhile(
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
            if gen == 3:
                sound.drop()
            if gen == 4:
                sound.prepare(next_track(5, "e"), (None, None), told)
            return plan(out, out_db, into, in_db, splice, gen, now, bend, downbeat)

        monkeypatch.setattr("ritmelli.audio.sound.plan", meanwhile)
        sound.prepare(next_track(2, "b"), (None, None), told)
        assert b.allow(10) and polls.quiet()
        sound.drop()
        assert b.closed.wait(1)
        sound.prepare(next_track(3, "c"), (None, None), told)
        assert told.wait(messages.Released, 2)[1:]
        sound.prepare(next_track(4, "d"), (None, None), told)
        [planned] = told.wait(Planned)
        sound.drop()
        assert e.closed.wait(1) and told.wait(messages.Released, 4)[3:]
    assert planned == Planned(
        375, 345, 27, 0.27, 0.0, hard(63.75, 0.02, "short_end"), 64.0
    )


def test_a_late_arm_lets_b_go_and_a_prepare_that_waited_plans(text: str) -> None:
    told, b = Told(), Tape(music(*[0.25] * 100), None)
    a, c = Tape(music(*[0.25] * 400), None), Tape(music(0.0, *[0.25] * 99), None)
    with rigged(text, told, tracks(a, b, c)) as (sound, _):
        sound.prepare(next_track(2, "b.webm"), (None, None), told)
        [planned] = told.plans()
        sound.send(messages.NotifyAt(5, 0, 63.6))
        sound.send(messages.Continue(6, 0))
        assert told.wait(messages.ReachedMark)
        sound.arm(started(planned, 2))
        sound.prepare(next_track(3, "c.webm"), (None, None), told)
        [_, following] = told.plans(2)
        told.wait(messages.Released)
    assert told.index(messages.TransitionLate(3)) < told.index(following)
    assert told.of(messages.Released) == [messages.Released("b.webm")]


def test_after_a_dropped_transition_ends_the_planner_takes_the_next_prepare(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told, a = Told(), Tape(music(*[0.25] * 400), None)
    polls, b = Polls(monkeypatch, told), Tape(music(*[0.25] * 100), None)
    with rigged(text, told, opener(a, b, Gate(music(0.25), 0))) as (sound, _):
        polls.rested(1)
        sound.prepare(next_track(2, "b.webm"), (None, None), told)
        [planned] = told.wait(Planned)
        polls.rested(2)
        sound.arm(started(planned, 2))
        assert b.closed.wait(1)
        sound.drop()
        sound.send(messages.Continue(6, 0))
        assert told.wait(messages.SpliceDone) and polls.rested(3)
        sound.prepare(next_track(3, "c.webm"), (None, None), told)
        assert polls.quiet()
