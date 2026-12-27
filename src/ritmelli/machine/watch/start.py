"""The stall watch: a thread that asks each part of the app, each TURN_S, whether it
goes on, and records one that does not. It also records a sleep, a suspension and a
held interpreter. It only reads, and restarts nothing."""

import asyncio
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from functools import partial
from operator import sub
from threading import Event, Thread
from typing import LiteralString, NamedTuple

from ritmelli import diagnostics
from ritmelli.machine.watch.jobs import Jobs
from ritmelli.machine.watch.parts import Part, parts
from ritmelli.machine.watch.tuning import (
    LAST_TURN_S,
    LONG_TURN_S,
    QUIET_S,
    TORN_S,
    TURN_S,
    WORKED,
)
from ritmelli.ports.realtime.run import awake

NAME = "stall-watch"


class Clocks(NamedTuple):
    """In seconds: the time awake, the time with the sleep of the PC in it, and the
    processor time of the app."""

    awake: float
    real: float
    worked: float


def _read() -> Clocks:
    """In Windows, awake() frees Python, and a thread that waits can hold it before the
    call comes back. Read last, the three are from before that."""
    real, worked = time.monotonic(), time.process_time()
    return Clocks(awake(), real, worked)


def clocks() -> Clocks:
    """What holds the app between two of the clocks counts in one and not in the other.
    So a read held for TORN_S or more is thrown away for a second one, the last. When
    that one is held too, `turn` makes up for it, so no hold is told as a sleep."""
    now = _read()
    return _read() if time.monotonic() - now.real >= TORN_S else now


class StallWatch:
    """A turn of LONG_TURN_S or more held the watch too. It says nothing of a part, so
    the wait of each starts over, and the watch tells what it was. The PC slept, told
    only for more than LONG_TURN_S. Or the app worked, so a call in C held the
    interpreter: the lines of the threads show it, unless its thread already went on. Or
    the app did not work: Windows suspended it, or such a call only waited. Each is told
    once in QUIET_S awake, from when its line is out, but always when it lasts as long
    as that. The last turn comes as the app closes, when a part may stop on purpose, so
    it tells only that a stall already told is over."""

    def __init__(self, watched: Sequence[Part], now: Clocks, /) -> None:
        self._parts, self._jobs, self._before = watched, Jobs(), now
        self._quiet_until = defaultdict[str, float](float)

    def turn(self, now: Clocks, /, *, last: bool) -> None:
        before = self._before
        real = max(now.real, before.real + now.awake - before.awake)
        self._before = now._replace(real=real)
        exact, real, worked = map(sub, self._before, before)
        turn, real = round(exact, 3), round(real, 3)
        asleep, held = real - turn, turn >= LONG_TURN_S and not last
        if held and worked >= exact * WORKED:
            stall = partial(diagnostics.stall, opens=True, thread=None, seconds=turn)
            self._tell(stall, "stall.interpreter", turn)
        elif held:
            suspended = partial(diagnostics.reason, lasted_seconds=turn)
            self._tell(suspended, "app.suspended", turn)
        if asleep > LONG_TURN_S and not last:
            slept = partial(diagnostics.reason, lasted_seconds=asleep)
            self._tell(slept, "app.slept", asleep)
        for part in (*self._parts, *self._jobs.threads(now.awake)):
            if real >= LONG_TURN_S:
                part.skip(now.awake, turn)
            if part.told or not last:
                part.see(now.awake)

    def _tell(
        self, tell: Callable[..., object], code: LiteralString, lasted: float
    ) -> None:
        if lasted >= QUIET_S or self._before.awake >= self._quiet_until[code]:
            tell(code)
            self._quiet_until[code] = awake() + QUIET_S


def start(loop: asyncio.AbstractEventLoop, /) -> Callable[[], None]:
    """Gives what stops it. A turn that breaks leaves a fault, and the next one runs.
    The first read of the clocks is kept, since no other shows a hold right after it.
    But when the time awake went on in it, the hold came between two of the clocks."""
    stopped = Event()

    def watch() -> None:
        began, first = awake(), _read()
        now = clocks() if first.awake - began >= TORN_S else first
        watching, last = StallWatch(parts(loop, now.awake), now), False
        while not last:
            last = stopped.wait(TURN_S)
            try:
                watching.turn(clocks(), last=last)
            except Exception as error:
                diagnostics.fault(error, NAME)

    thread = Thread(target=watch, name=NAME, daemon=True)
    thread.start()

    def stop() -> None:
        stopped.set()
        thread.join(LAST_TURN_S)

    return stop
