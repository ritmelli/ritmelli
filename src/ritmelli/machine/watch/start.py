"""The stall watch: a thread that asks each part of the app, each TURN_S, whether it
goes on, and records one that does not. It only reads, and restarts nothing."""

import time
from collections.abc import Callable, Sequence
from operator import sub
from threading import Event, Thread
from typing import NamedTuple

from ritmelli import diagnostics
from ritmelli.health.episode import QUIET_S
from ritmelli.machine.watch.parts import Part, parts
from ritmelli.machine.watch.tuning import LAST_TURN_S, LONG_TURN_S, TURN_S, WORKED
from ritmelli.ports.realtime.run import awake

NAME = "stall-watch"


class Clocks(NamedTuple):
    """In seconds: the time awake, the time with the sleep of the PC in it, and the
    processor time of the app."""

    awake: float
    real: float
    worked: float


def clocks() -> Clocks:
    """In Windows, awake() frees Python, and a thread that waits can hold it before the
    call comes back. Read last, the three are from before that."""
    worked, real = time.process_time(), time.monotonic()
    return Clocks(awake(), real, worked)


class StallWatch:
    """A turn of LONG_TURN_S or more held the watch too. It says nothing of a part, so
    the wait of each starts over, and the watch tells what it was. The PC slept, told
    only for more than LONG_TURN_S. Or the app worked, so a call in C held the
    interpreter: the lines of the threads show it, unless its thread already went on. Or
    the app did not work: Windows suspended it, or such a call only waited. Each is told
    once in QUIET_S, but always when it lasts as long as that. The last turn comes as
    the app closes, when a part may stop on purpose, so it tells only that a stall
    already told is over."""

    def __init__(self, watched: Sequence[Part], now: Clocks, /) -> None:
        self._parts, self._before = watched, now
        self._quiet_until = dict[str, float]()

    def turn(self, now: Clocks, /, *, last: bool) -> None:
        before, self._before = self._before, now
        turn, real, worked = map(sub, now, before)
        asleep, held = real - turn, turn >= LONG_TURN_S and not last
        if held and worked >= turn * WORKED:
            if self._due("stall.interpreter"):
                diagnostics.stall(
                    "stall.interpreter", opens=True, thread=None, seconds=turn
                )
        elif held and self._due("app.suspended"):
            diagnostics.reason("app.suspended", lasted_seconds=turn)
        if asleep > LONG_TURN_S and not last and self._due("app.slept"):
            diagnostics.reason("app.slept", lasted_seconds=asleep)
        for part in self._parts:
            if real >= LONG_TURN_S:
                part.skip(now.awake, turn)
            if part.told or not last:
                part.see(now.awake)

    def _due(self, code: str, /) -> bool:
        now = self._before.real
        due = now >= self._quiet_until.get(code, now)
        if due:
            self._quiet_until[code] = now + QUIET_S
        return due


def start() -> Callable[[], None]:
    """Gives what stops it. A turn that breaks leaves a fault, and the next one runs."""
    stopped = Event()

    def watch() -> None:
        now = clocks()
        watching, last = StallWatch(parts(now.awake), now), False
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
