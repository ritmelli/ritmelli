import signal
import threading
import time
from collections.abc import Callable, Generator, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from queue import SimpleQueue
from types import ModuleType, SimpleNamespace
from typing import Any, override
from unittest.mock import Mock, call

import pytest

from ritmelli.audio import run as audio
from ritmelli.audio.core.meters import Meter
from ritmelli.audio.mock import meter
from ritmelli.diagnostics.box import running
from ritmelli.diagnostics.calls import Record, record_with
from ritmelli.diagnostics.calls_test import Told
from ritmelli.machine.watch import start
from ritmelli.machine.watch.parts import Part, parts
from ritmelli.machine.watch.parts_test import scripted
from ritmelli.machine.watch.start import Clocks
from ritmelli.machine.watch.tuning import LAST_TURN_S
from ritmelli.reports.allowlist_test import SECRETS


def asleep(seconds: float, /) -> Clocks:
    """The app worked before the PC slept, in the same turn."""
    return Clocks(0.0, seconds, 0.5)


NIGHT = asleep(8 * 3600.0)
SILENCE = meter(0, 0.0)
STALL = ("stall.sound", {"seconds": 3.0})
SLEPT = ("app.slept", {"lasted_seconds": 28800.0})


def over(lasted: float, /) -> tuple[str, Any]:
    return "stall.sound", {"over": True, "lasted_seconds": lasted}


def suspended(lasted: float, /) -> tuple[str, Any]:
    return "app.suspended", {"lasted_seconds": lasted}


def silence(*frames: int | None) -> list[Meter | None]:
    """The meters of a sound with no song on: the frame goes on, and not `aired`."""
    return [None if each is None else replace(SILENCE, frame=each) for each in frames]


class Pc:
    """A PC that was on and asleep before the watch starts, so its clocks differ. They
    go on by each wait of the watch, and by what holds the whole app in that turn. That
    comes right after as many reads of a clock as each of `after` says: 0 is still in
    the wait, and from 1 to 3 the watch has read some of its clocks and not the rest, or
    not come back from the last. The app closes once each job ended."""

    def __init__(
        self, recorded: Told, monkeypatch: pytest.MonkeyPatch, /, *after: int
    ) -> None:
        self.recorded, self.patch, self.after = recorded, monkeypatch, after
        self.loop = Mock(is_running=lambda: False)

    def told(
        self,
        *held: Clocks | float,
        sound: str | Sequence[Meter | None] = "",
        starting: Clocks | float = 0.0,
        closed: Clocks | float = 0.0,
        writing: Clocks | float = 0.0,
    ) -> list[tuple[str, Any]]:
        """The code and the numbers of each line. A number held the app with no work,
        for so many seconds. `sound` is the script of the sound, or the meters the one
        of the app gives: the first as the watch starts, and the last from then on.
        `starting` holds the app in the first read of the clocks, which begins with one
        more of the time awake. The app closes `closed` after the last turn, and
        `writing` holds the first line before it is out. The `at` of a line is its
        second awake."""
        now, left, ended = Clocks(100.0, 28900.0, 7.0), iter(held), threading.Event()

        def after(by: Clocks | float, /) -> Iterator[Clocks | float]:
            return iter([by if reads in self.after else 0.0 for reads in range(8)])

        holds, delay = after(starting), iter([writing])
        next(holds)

        def go_on(by: Clocks | float, /) -> None:
            nonlocal now
            by = by if isinstance(by, Clocks) else Clocks(by, by, 0.0)
            now = Clocks(*map(sum, zip(now, by, strict=True)))

        def clock(name: str, /) -> Callable[[], float]:
            def read() -> float:
                seconds = getattr(now, name)
                go_on(next(holds, 0.0))
                return seconds

            return read

        def put(record: Record, /) -> None:
            go_on(next(delay, 0.0))
            self.recorded.append(record | {"at": now.awake - 100.0})

        class Paced(threading.Event):
            @override
            def wait(self, timeout: float | None = None) -> bool:
                nonlocal holds
                if (by := next(left, None)) is None:
                    running.clear()
                    by = closed
                    ended.set()
                else:
                    go_on(timeout or 0.0)
                holds = after(by)
                go_on(next(holds))
                return ended.is_set()

        clocks = {"monotonic": clock("real"), "process_time": clock("worked")}
        self.patch.setattr(start, "Event", Paced)
        self.patch.setattr(start, "awake", clock("awake"))
        self.patch.setattr(start, "time", SimpleNamespace(**clocks))
        record_with(put)

        def watched(loop: Any, began: float, /) -> list[Part]:
            if isinstance(sound, str):
                return [scripted(sound, began)]
            return parts(loop, began)

        meters = iter(sound)
        self.patch.setattr(start, "parts", watched)
        self.patch.setattr(audio, "meter", lambda: next(meters, sound[-1]))
        self.recorded.clear()
        self.loop.reset_mock()
        stop = start.start(self.loop)
        assert ended.wait(1)
        stop()
        lines = self.recorded
        return [(each.get("code", each["kind"]), each.get("numbers")) for each in lines]


@pytest.fixture
def pc(recorded: Told, monkeypatch: pytest.MonkeyPatch) -> Pc:
    return Pc(recorded, monkeypatch, 0)


def test_a_sound_that_gives_no_new_frame_is_told_once(pc: Pc) -> None:
    frames = [None, *(meter(each, 0.0) for each in (0, 0, 0, 0, 0, 0, 1))]
    assert pc.told(*[0.0] * 7, sound=frames) == [STALL, over(6.0)]
    assert "stuck" not in str(pc.recorded)


def test_only_a_frame_newer_than_the_one_the_wait_began_with_is_a_sound_that_goes_on(
    pc: Pc,
) -> None:
    pc.patch.setattr(threading.current_thread(), "name", "ritmelli-sound")
    late = silence(None, None, 0, 0, 0, 0, 0, 1, 2, 3)
    assert pc.told(*[0.0] * 9, sound=late) == [STALL, over(5.0)]
    played = silence(None, None, 1, 2, 3, 4, 5, 5, 5, 5, 6)
    assert pc.told(*[0.0] * 10, sound=played) == [STALL, over(4.0)]
    first = pc.recorded[0]["threads"][0]
    assert (first["name"], first["stuck"]) == ("ritmelli-sound", True)
    assert pc.told(*[0.0] * 4, sound=silence(7, 7, 7, 7, 8)) == [STALL, over(4.0)]
    woken = pc.told(0.0, NIGHT, 0.0, 0.0, 0.0, sound=silence(1, 2, 50))
    assert woken == [SLEPT, STALL]
    assert pc.told(0.0, 0.0, 0.0, sound=silence(None)) == [STALL]


def test_a_night_asleep_is_no_part_of_a_stall_and_the_wait_starts_over(pc: Pc) -> None:
    assert pc.told(0.0, 0.0, NIGHT, 0.0, 0.0, sound="xxxxx") == [SLEPT]
    again = pc.told(0.0, 0.0, NIGHT, 0.0, 0.0, 0.0, sound="xxxxxxx")
    assert again == [SLEPT, STALL]
    assert pc.told(2.0, sound="x") == [suspended(3.0)]
    assert pc.told(1.9996, sound="x") == [suspended(3.0)]
    assert pc.told(0.0, 1.5, sound="xxx") == [("stall.sound", {"seconds": 3.5})]
    due = [("stall.sound", {"seconds": 3.99})]
    assert pc.told(1.99, 0.0, sound=silence(7)) == due
    quiet = [STALL, over(4.0), SLEPT, ("stall.sound", {"seconds": 60.75})]
    script = "xxx." + "x" * 62
    assert pc.told(*[0.0] * 4, NIGHT, 0.75, *[0.0] * 59, sound=script) == quiet


def test_a_stall_already_told_goes_on_without_the_turn_the_app_was_suspended(
    pc: Pc,
) -> None:
    told = pc.told(0.0, 0.0, 0.0, 9.0, 0.0, sound="xxxx")
    assert told == [STALL, suspended(10.0), over(4.0)]
    told = pc.told(*[0.0] * 8, 90.0, 0.0, sound="x" * 9)
    assert told == [STALL, suspended(91.0), over(9.0)]


def test_as_the_app_closes_a_stall_already_told_may_end_and_no_new_one_is_told(
    pc: Pc,
) -> None:
    assert pc.told(0.0, 0.0, 0.0, sound="xxx.", closed=0.5) == [STALL, over(3.5)]
    assert pc.told(0.0, 0.0, 0.0, sound="xxxx", closed=0.5) == [STALL]
    assert pc.told(0.0, 0.0, sound="xxx", closed=1.0) == []
    assert pc.told(0.0, 0.0, 0.0, sound="xxx.", closed=NIGHT) == [STALL, over(3.0)]
    broken: list[Any] = [*silence(7, 7, 7, 7), "no meter"]
    assert pc.told(0.0, 0.0, 0.0, sound=broken) == [STALL, ("fault", None)]


@contextmanager
def defer_timeout() -> Generator[None]:
    """An alarm can strand an unstarted thread or leave an event's lock held."""
    alarm = getattr(signal, "SIGALRM", None)
    if alarm is None or not callable(handler := signal.getsignal(alarm)):
        yield
        return
    pending = Mock()
    try:
        signal.signal(alarm, pending)
        yield
    finally:
        signal.signal(alarm, handler)
        if pending.called:
            signal.raise_signal(alarm)


@contextmanager
def held_watch(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    module: ModuleType,
    stopped: threading.Event,
    freed: threading.Event,
) -> Generator[list[threading.Thread]]:
    """An interrupted join can mark a thread dead while it is still enumerated."""
    workers: list[threading.Thread] = []
    deadline: float | None = None

    class Worker(threading.Thread):
        @override
        def start(self) -> None:
            with defer_timeout():
                super().start()
                workers.append(self)

    def finish() -> None:
        nonlocal deadline
        if not workers:
            return
        if deadline is None:
            deadline = time.monotonic() + 12.5
        stopped.set()
        freed.set()
        for worker in workers:
            worker.join(deadline - time.monotonic())
            while worker in threading.enumerate():
                left = deadline - time.monotonic()
                assert left > 0, f"{worker.name} did not stop"
                time.sleep(min(0.01, left))
        workers.clear()

    for event in (stopped, freed):
        monkeypatch.setattr(event, "set", defer_timeout()(event.set))
    monkeypatch.setattr(module, "Thread", Worker)
    request.addfinalizer(finish)
    try:
        yield workers
    finally:
        finish()


@pytest.mark.timeout(10)
def test_a_turn_that_breaks_leaves_a_fault_and_stop_does_not_wait_out_one_that_hangs(
    recorded: Told, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    hung, freed, broken = SimpleQueue[None](), threading.Event(), iter([True])

    class Eager(threading.Event):
        @override
        def wait(self, timeout: float | None = None) -> bool:
            return self.is_set()

    def ask() -> tuple[bool, None]:
        if next(broken, False):
            raise LookupError(*SECRETS)
        hung.put(None)
        return freed.wait(), None

    def now() -> float:
        return 0.0

    monkeypatch.setattr(start, "awake", now)
    monkeypatch.setattr(start, "time", SimpleNamespace(monotonic=now, process_time=now))
    stopped = Eager()
    stopping = Mock(wraps=stopped, join=Mock())
    monkeypatch.setattr(start, "Event", lambda: stopping)
    only = Mock(return_value=[Part("stall.sound", 3.0, ask, 0.0)])
    monkeypatch.setattr(start, "parts", only)
    with held_watch(request, monkeypatch, start, stopped, freed) as workers:
        stop = start.start(Mock())
        [thread] = workers
        hung.get()
        stopping.join.side_effect = thread.join
        monkeypatch.setattr(thread, "join", stopping.join)
        before = len(stopping.mock_calls)
        stop()
        asked = stopping.mock_calls[before:]
    assert asked == [call.set(), call.join(LAST_TURN_S)]
    assert (thread.name, thread.daemon) == (start.NAME, True)
    assert 0.9 < LAST_TURN_S <= 1.0
    [fault] = recorded
    assert fault["opens"]
    assert (fault["where"], fault["fault"]["type"]) == ("stall-watch", "LookupError")
    assert not [each for each in SECRETS if each in str(recorded)]
