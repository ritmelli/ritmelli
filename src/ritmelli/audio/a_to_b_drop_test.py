import threading
from collections.abc import Callable
from typing import override

import pytest

from ritmelli.audio import messages, run
from ritmelli.audio.a_to_b_test import (
    Polls,
    Told,
    manual_playback,
    next_track,
    rigged,
    started,
    tracks,
)
from ritmelli.audio.beat.downbeat import Downbeat
from ritmelli.audio.core.splice import Splice
from ritmelli.audio.effects import (
    GainAimed,
    LoadDeck,
    LoudnessMeasured,
    Plan,
    PrepareTransition,
)
from ritmelli.audio.feeder import Claims, Kept
from ritmelli.audio.feeder_test import Tape, music, opener
from ritmelli.audio.lap_test import no_dll
from ritmelli.audio.loudness.meter_test import tone
from ritmelli.audio.loudness_level_test import Measures
from ritmelli.audio.ring_test import text as text
from ritmelli.audio.run_test import detached as detached
from ritmelli.audio.sound import Sound
from ritmelli.audio.sound_test import Realtime, drawer
from ritmelli.audio.transition.planner import Planned, plan
from ritmelli.audio.transition.planner_test import hard


class Watched(Told):
    def __init__(self, b: Tape) -> None:
        super().__init__()
        self.b, self.open_at_splice_done = b, list[bool]()

    @override
    def __call__(self, said: object) -> None:
        if isinstance(said, messages.SpliceDone):
            self.open_at_splice_done.append(not self.b.closed.is_set())
        super().__call__(said)


class Meeting(threading.Condition):
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__()
        self.drop: Callable[[], None] | None = None
        self.steps, self.dropped = list[str](), list[tuple[str, str]]()
        met = self

        class Holding:
            def __init__(self) -> None:
                self.lock = threading.Lock()

            def __enter__(self) -> None:
                if threading.current_thread().name == "dropper":
                    met.step("blocked")
                self.lock.acquire()

            def __exit__(self, *_: object) -> None:
                self.lock.release()
                name = threading.current_thread().name
                if name == "ritmelli-planner" and "blocked" in met.steps:
                    assert met.until("dropped")

        class Raced(Claims):
            @override
            def drop(self, stream: str) -> None:
                name = threading.current_thread().name
                if name in ("ritmelli-planner", "dropper"):
                    met.dropped.append((name, stream))
                if name == "ritmelli-planner" and stream == "b.webm":
                    met.meet()
                super().drop(stream)

        monkeypatch.setattr("ritmelli.audio.sound.Lock", Holding)
        monkeypatch.setattr("ritmelli.audio.sound.Claims", Raced)

    def meet(self) -> None:
        drop, self.drop = self.drop, None
        if drop is not None:
            threading.Thread(target=self._drop, args=(drop,), name="dropper").start()
            assert self.until("blocked", "dropped")

    def _drop(self, drop: Callable[[], None]) -> None:
        drop()
        self.step("dropped")

    def step(self, name: str) -> None:
        with self:
            self.steps.append(name)
            self.notify_all()

    def until(self, *names: str) -> bool:
        with self:
            return self.wait_for(lambda: any(name in self.steps for name in names), 1)


def test_a_prepare_asked_again_after_a_drop_plans_on_the_same_kept_end_of_a(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told, ends = Told(), list[tuple[int, int, bool]]()

    def kept_end(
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
        ends.append((out.first, len(out.blocks), now() >= 61.0))
        return plan(out, out_db, into, in_db, splice, gen, now, bend, downbeat)

    monkeypatch.setattr("ritmelli.audio.sound.plan", kept_end)
    a = Tape(music(*[0.25] * 400), None)
    b, c = (Tape(music(*[0.25] * 100), None) for _ in range(2))
    with rigged(text, told, opener(a, b, c)) as (sound, _):
        sound.prepare(next_track(2, "b.webm"), (None, None), told, None)
        assert told.wait(Planned)
        sound.drop()
        sound.send(messages.NotifyAt(5, 0, 61.0))
        sound.send(messages.Continue(6, 0))
        assert told.wait(messages.ReachedMark)
        sound.prepare(next_track(3, "c.webm"), (None, None), told, None)
        assert len(told.wait(Planned, 2)) == 2
    assert ends == [(0, 400, False), (0, 400, True)]


def test_a_drop_with_the_transition_armed_cancels_it_and_lets_b_go_at_its_splice_done(
    text: str,
) -> None:
    a, b = Tape(music(*[0.25] * 400), None), Tape(music(*[0.25] * 3000), None)
    told = Watched(b)
    with rigged(text, told, opener(a, b)) as (sound, _):
        sound.prepare(next_track(2, "b.webm"), (None, None), told, None)
        [planned] = told.wait(Planned)
        sound.arm(started(planned, 2))
        sound.drop()
        told.wait(messages.Released)
    assert told.open_at_splice_done == [True]
    assert told.of(messages.Released) == [messages.Released("b.webm")]


def test_a_prepare_asked_with_the_transition_armed_waits_for_the_splice_and_plans_out_of_b(
    text: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    advance = manual_playback(monkeypatch)
    told, a = Told(), Tape(music(*[0.25] * 60), None)
    b, c = Tape(music(*[0.25] * 1300), None), Tape(music(*[0.25] * 100), None)
    polls = Polls(monkeypatch, told)
    with rigged(text, told, tracks(a, b, c), advance=advance) as (sound, _):
        assert polls.rested(1)
        sound.prepare(next_track(2, "b.webm"), (None, None), told, None)
        [planned] = told.plans()
        assert polls.rested(2)
        sound.arm(started(planned, 2))
        sound.prepare(next_track(3, "c.webm"), (None, None), told, None)
        assert polls.rested(3) and told.of(Planned) == [planned]
        sound.send(messages.Continue(6, 0))
        advance(planned.at_block + 1)
        sound.send(messages.Hold(7, 1))
        advance(1)
        assert len(told.wait(messages.Held, 2)) == 2 and told.of(messages.HandedOver)
        assert polls.recheck() and not c.reading.is_set()
        sound.send(messages.Continue(8, 1))
        advance(planned.in_from_block)
        [_, following] = told.plans(2)
    assert told.index(told.of(messages.SpliceDone)[0]) < told.index(following)
    assert following == Planned(
        1275, 1245, 25, 0.25, 0, hard(12.75, 0, "short_start"), 13.0
    )


def test_a_drop_as_the_planner_wakes_leaves_it_waiting_for_the_next_prepare(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told, drops, dropped = Told(), list[Callable[[], None]](), threading.Event()

    class Woken(threading.Condition):
        @override
        def wait_for[T](
            self, predicate: Callable[[], T], timeout: float | None = None
        ) -> T:
            woke = super().wait_for(predicate, timeout)
            if drops and threading.current_thread().name == "ritmelli-planner":
                drops.pop()()
                dropped.set()
            return woke

    monkeypatch.setattr("ritmelli.audio.sound.Condition", Woken)
    a, c = Tape(music(*[0.25] * 400), None), Tape(music(*[0.25] * 100), None)
    with rigged(text, told, opener(a, c)) as (sound, _):
        drops.append(sound.drop)
        sound.prepare(next_track(2, "b.webm"), (None, None), told, None)
        assert dropped.wait(1)
        sound.prepare(next_track(3, "c.webm"), (None, None), told, None)
        assert len(told.wait(Planned)) == 1


def test_a_drop_as_the_planner_takes_the_next_deck_lets_go_of_c_and_not_of_b_again(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    told, met, a = Told(), Meeting(monkeypatch), Tape(music(*[0.25] * 400), None)
    b, c = Tape(music(*[0.25] * 100), None), Tape(music(*[0.25] * 100), None)
    with rigged(text, told, opener(a, b, c)) as (sound, _):
        sound.prepare(next_track(2, "b.webm"), (None, None), told, None)
        assert told.wait(Planned)
        met.drop = sound.drop
        sound.prepare(next_track(3, "c.webm"), (None, None), told, None)
        assert met.until("dropped")
    assert met.dropped == [("ritmelli-planner", "b.webm"), ("dropper", "c.webm")]


def test_a_record_read_whole_on_the_next_deck_starts_whole_on_the_deck_on_air(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decks: list[Measures] = []

    def deck(capacity: int) -> Measures:
        decks.append(Measures(capacity))
        return decks[-1]

    monkeypatch.setattr("ritmelli.audio.sound.Deck", deck)
    told, quiet = Told(), Tape(tone(1.0, 0.01), None)
    tapes = opener(Tape(tone(1.0, 0.5), None), quiet)
    sound = Sound(
        lambda: None,
        no_dll,
        tapes,
        drawer(),
        12000,
        Realtime(),
        run.on_event,
        None,
        None,
    )
    run.attach(sound, told, lambda _stream, _done: lambda: None)
    prepared = LoadDeck("https://n", 0.0, False, None, "youtube:n")
    load = LoadDeck("https://n?again", 0.0, False, None, "youtube:n")
    sound.start()
    try:
        run.prepare_transition(PrepareTransition(prepared, None), told)
        assert decks[1].whole.wait(1)
        run.load_deck(load, told)
        assert told.wait(GainAimed) and quiet.closed.wait(1)
    finally:
        sound.stop()
    [(_, lufs, gain, _)] = decks[1].measures
    assert decks[0].measures == [(0, lufs, gain, True)]
    aimed = [said for said in told if isinstance(said, LoudnessMeasured | GainAimed)]
    assert aimed == [LoudnessMeasured(load, lufs), GainAimed(load, gain)]
