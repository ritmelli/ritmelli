import threading
from collections.abc import Callable
from functools import partial

import pytest

from ritmelli.audio import run
from ritmelli.audio.a_to_b_executors_test import HANDED, B, C, armed_with
from ritmelli.audio.effects import (
    AdoptDeck,
    ArmTransition,
    DeckEnded,
    DeckFed,
    DeckHandedOver,
    DeckStarted,
    DeckStarved,
    GainAimed,
    LoudnessMeasured,
    MarkDeck,
    StopDeck,
    TransitionEnded,
)
from ritmelli.audio.loudness.meter import gain_db
from ritmelli.audio.messages import (
    Ended,
    Fed,
    Load,
    Measured,
    NotifyAt,
    SpliceDone,
    Started,
    Starved,
    TransitionLate,
)
from ritmelli.audio.run_test import detached as detached
from ritmelli.kernel import Emit


class Contended:
    def __init__(self) -> None:
        self.inner, self.moved = threading.Lock(), threading.Condition()
        self.steps: list[str] = []

    def __enter__(self) -> None:
        if not self.inner.acquire(blocking=False):
            self.step("waits")
            self.inner.acquire()

    def __exit__(self, *_: object) -> None:
        self.inner.release()

    def step(self, name: str) -> None:
        with self.moved:
            self.steps.append(name)
            self.moved.notify_all()

    def until(self, *names: str) -> bool:
        with self.moved:
            return self.moved.wait_for(lambda: any(n in self.steps for n in names), 1)


@pytest.mark.parametrize(
    "person", [partial(run.load_deck, C), partial(run.stop_deck, StopDeck())]
)
def test_a_load_or_a_stop_before_the_handover_reaches_the_owner_wins_over_it(
    person: Callable[[Emit], None],
) -> None:
    sound, posted, _ = armed_with(B)
    person(posted.append)
    sound.calls.clear()
    for answer in (HANDED, SpliceDone(2, 49440, 7.2, False), TransitionLate(2)):
        run.on_event(answer)
    run.arm_transition(ArmTransition("q2"), posted.append)
    run.mark_deck(MarkDeck(1.0), posted.append)
    assert (sound.calls, posted) == ([NotifyAt(5, 0, 1.0)], [])


def test_a_load_in_the_overlap_leaves_the_end_of_the_cut_splice_to_come_out() -> None:
    _, posted, arm = armed_with(B)
    run.on_event(HANDED)
    run.load_deck(C, posted.append)
    run.on_event(SpliceDone(2, 49440, 7.2, False))
    assert posted[2:] == [TransitionEnded(arm, 49440, 7.2, False)]


def test_a_load_while_the_tick_takes_the_handover_waits_and_goes_to_the_deck_on_air(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock = Contended()
    monkeypatch.setattr("ritmelli.audio.run.RLock", lambda: lock)
    sound, posted, _ = armed_with(B)

    def person() -> None:
        run.load_deck(C, posted.append)
        lock.step("loaded")

    def meanwhile(
        arm: ArmTransition,
        frame: int,
        seconds: float,
        out_seconds: float,
        file_end: float,
    ) -> DeckHandedOver:
        threading.Thread(target=person).start()
        assert lock.until("waits")
        return DeckHandedOver(arm, frame, seconds, out_seconds, file_end)

    monkeypatch.setattr("ritmelli.audio.run.DeckHandedOver", meanwhile)
    run.on_event(HANDED)
    assert lock.until("loaded")
    run.on_event(Started(4, 96000, 0.0))
    run.mark_deck(MarkDeck(1.0), posted.append)
    decks = [call.deck for call in sound.calls if isinstance(call, Load | NotifyAt)]
    assert (decks, posted[-1]) == ([1, 1], DeckStarted(C, 96000, 0.0))


@pytest.mark.parametrize("loaded", [False, True])
def test_the_end_and_the_measure_of_b_before_the_adopt_come_out_with_it(
    loaded: bool,
) -> None:
    _, posted, _ = armed_with(B)
    dry = (Starved(3, 95040), Fed(3))
    for event in (HANDED, Measured(3, -11.0, True), *dry, Ended(3, 96000, 20.0)):
        run.on_event(event)
    if loaded:
        run.load_deck(C, posted.append)
    run.adopt_deck(adopt := AdoptDeck(), posted.append)
    run.on_event(Measured(3, -12.0, True))
    adopted = [
        LoudnessMeasured(adopt, -11.0),
        GainAimed(adopt, gain_db(-11.0)),
        DeckStarved(adopt),
        DeckFed(adopt),
        DeckEnded(adopt, 96000, 20.0),
        LoudnessMeasured(adopt, -12.0),
        GainAimed(adopt, gain_db(-12.0)),
    ]
    assert posted[2:] == ([] if loaded else adopted)
