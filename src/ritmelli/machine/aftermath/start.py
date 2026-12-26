"""The thread that reads the aftermath: what a process with no journal of its own left
behind."""

import sys
from collections.abc import Callable
from pathlib import Path
from threading import Event, Thread

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.machine.aftermath.updater import Updater
from ritmelli.machine.installed import UPDATE_FOLDER

FIRST_S = Constant(20.0, "s", why="Until then the sound that starts has the PC.")
EVERY_S = Constant(600.0, "s", why="The app can stay open for days.")
STOP_S = Constant(
    1.0, "s", why="A read that hangs must not hold the app open once it is closed."
)


def _turns(stopped: Event, read: Callable[[], None], /) -> None:
    """A read that breaks leaves one fault until one goes well again."""
    wait, broken = FIRST_S, False
    while not stopped.wait(wait):
        try:
            read()
        except Exception as error:
            if not broken:
                diagnostics.fault(error, "aftermath.updater")
            broken = True
        else:
            broken = False
        wait = EVERY_S


def start() -> Callable[[], None]:
    """Gives what stops it."""
    stopped = Event()
    updater = Updater(Path(sys.executable).with_name(UPDATE_FOLDER))
    thread = Thread(
        target=_turns, args=(stopped, updater.read), name="aftermath", daemon=True
    )
    thread.start()

    def stop() -> None:
        stopped.set()
        thread.join(STOP_S)

    return stop
