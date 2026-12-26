"""The stall watch: a thread that asks each part of the app, each TURN_S, whether it
goes on, and records one that does not. It only reads, and restarts nothing."""

import time
from collections.abc import Callable, Sequence
from threading import Event, Thread

from ritmelli import diagnostics
from ritmelli.machine.watch.jobs import Jobs
from ritmelli.machine.watch.parts import Part, parts
from ritmelli.machine.watch.tuning import LAST_TURN_S, LONG_TURN_S, TURN_S

NAME = "stall-watch"


class StallWatch:
    """A turn of LONG_TURN_S or more held the watch too, as when the PC slept or Windows
    suspended the app. It says nothing of a part, so the wait of each starts over. The
    last turn comes as the app closes, when a part may stop on purpose, so it tells only
    that a stall already told is over."""

    def __init__(self, watched: Sequence[Part], now: float, /) -> None:
        self._parts, self._jobs, self._before = watched, Jobs(), now

    def turn(self, now: float, /, *, last: bool) -> None:
        turn, self._before = now - self._before, now
        for part in (*self._parts, *self._jobs.threads(now)):
            if turn >= LONG_TURN_S:
                part.skip(now, turn)
            if part.told or not last:
                part.see(now)


def start() -> Callable[[], None]:
    """Gives what stops it, after one last turn: a job that held the app open ended just
    before. A turn that breaks leaves a fault, and the next one runs."""
    stopped = Event()

    def watch() -> None:
        now = time.monotonic()
        watching, last = StallWatch(parts(now), now), False
        while not last:
            last = stopped.wait(TURN_S)
            try:
                watching.turn(time.monotonic(), last=last)
            except Exception as error:
                diagnostics.fault(error, NAME)

    thread = Thread(target=watch, name=NAME, daemon=True)
    thread.start()

    def stop() -> None:
        stopped.set()
        thread.join(LAST_TURN_S)

    return stop
