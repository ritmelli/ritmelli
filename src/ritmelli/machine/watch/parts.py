"""The parts of the app that must always go on, and how each shows that it did: the
sound by its frame, the connection by an answer, the window by what Windows says of it.
Asking one takes no lock of the sound and waits for nobody."""

import asyncio
import contextlib
import math
import sys
import threading
from collections.abc import Callable
from typing import LiteralString

from ritmelli import diagnostics
from ritmelli.audio import run as audio
from ritmelli.machine.watch.tuning import CONNECTION_S, QUIET_S, SOUND_S, WINDOW_S
from ritmelli.ports.window import run as window

SOUND_THREAD = "ritmelli-sound"

type Ask = Callable[[], tuple[bool, int | None]]


class Part:
    """`ask` says whether the part went on since it was last asked, and the ident of its
    thread, when known. One that stands still for `after` seconds is told once, with the
    lines of each thread, and again, with `over`, when it goes on. It is told anew only
    QUIET_S after that, so one that comes and goes leaves two lines each QUIET_S."""

    def __init__(
        self, code: LiteralString, after: float, ask: Ask, now: float, /
    ) -> None:
        self._code: LiteralString = code
        self._after, self._ask = after, ask
        self._went_on, self._quiet_until = now, -math.inf
        self.told = False

    def see(self, now: float, /) -> None:
        went_on, thread = self._ask()
        lasted = round(now - self._went_on, 3)
        if went_on:
            self._went_on = now
            if self.told:
                self.told, self._quiet_until = False, now + QUIET_S
                diagnostics.health(
                    self._code, opens=False, over=True, lasted_seconds=lasted
                )
        elif not self.told and lasted >= self._after and now >= self._quiet_until:
            self.told = self._tell(thread, lasted)

    def _tell(self, thread: int | None, lasted: float, /) -> bool:
        return diagnostics.stall(self._code, opens=True, thread=thread, seconds=lasted)

    def skip(self, now: float, turn: float, /) -> None:
        """The whole app stood still in this turn, so the wait of a part starts over. A
        stall already told, and the quiet after one, go on without this turn."""
        self._went_on = self._went_on + turn if self.told else now
        self._quiet_until += turn


def sound() -> Ask:
    """The frame goes on with no device too. With no frame yet, the sound has not begun
    to go on. The first ask, here, only takes the frame there is already."""
    frame: int | None = None

    def ask() -> tuple[bool, int | None]:
        nonlocal frame
        before, meter = frame, audio.meter()
        frame = None if meter is None else meter.frame
        if frame != before:
            return True, None
        threads = {each.name: each.ident for each in threading.enumerate()}
        return False, threads.get(SOUND_THREAD)

    ask()
    return ask


def connection(loop: asyncio.AbstractEventLoop, /) -> Ask:
    """The loop that answers each page. It is asked again only once it answered. One
    that does not run is an app that opens or closes, and not a stall."""
    thread: int | None = None
    answered = True

    def answer() -> None:
        nonlocal thread, answered
        thread, answered = threading.get_ident(), True

    def ask() -> tuple[bool, int | None]:
        nonlocal answered
        if not loop.is_running():
            return True, thread
        if not answered:
            return False, thread
        answered = False
        with contextlib.suppress(RuntimeError):
            loop.call_soon_threadsafe(answer)
        return True, thread

    return ask


def responds() -> Ask:
    """Windows waits itself before it says that a window does not respond. So the window
    went on until the look that first hears it, and the wait begins there."""
    hung: int | None = None

    def ask() -> tuple[bool, int | None]:
        nonlocal hung
        before, hung = hung, window.hung()
        return before is None or hung is None, hung

    return ask


def parts(loop: asyncio.AbstractEventLoop, now: float, /) -> list[Part]:
    """Only Windows says that a window hangs, so off Windows the window is no part."""
    asked = [
        Part("stall.sound", SOUND_S, sound(), now),
        Part("stall.connection", CONNECTION_S, connection(loop), now),
    ]
    if sys.platform == "win32":
        asked.append(Part("stall.window", WINDOW_S, responds(), now))
    return asked
