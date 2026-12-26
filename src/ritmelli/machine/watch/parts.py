"""The parts of the app that must always go on, and how each shows that it did: the
sound, by its frame. Asking one takes no lock of the sound and waits for nobody."""

import threading
from collections.abc import Callable
from typing import LiteralString

from ritmelli import diagnostics
from ritmelli.audio import run as audio
from ritmelli.health.episode import QUIET_S
from ritmelli.machine.watch.tuning import SOUND_S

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
        self._went_on = self._quiet_until = now
        self._told = False

    def see(self, now: float, /) -> None:
        went_on, thread = self._ask()
        lasted = now - self._went_on
        if went_on:
            self._went_on = now
            if self._told:
                self._told, self._quiet_until = False, now + QUIET_S
                diagnostics.health(
                    self._code, opens=False, over=True, lasted_seconds=lasted
                )
        elif not self._told and lasted >= self._after and now >= self._quiet_until:
            self._told = True
            self._tell(thread, lasted)

    def _tell(self, thread: int | None, lasted: float, /) -> None:
        diagnostics.stall(self._code, opens=True, thread=thread, seconds=lasted)

    def skip(self, now: float, turn: float, /) -> None:
        """The whole app stood still in this turn, so the wait of a part starts over. A
        stall already told goes on, without this turn."""
        self._went_on = self._went_on + turn if self._told else now


def sound() -> Ask:
    """The frame goes on with no device too. With no frame yet, the sound has not begun
    to go on."""
    frame: int | None = None

    def ask() -> tuple[bool, int | None]:
        nonlocal frame
        before, meter = frame, audio.meter()
        frame = None if meter is None else meter.frame
        threads = {each.name: each.ident for each in threading.enumerate()}
        return frame != before, threads.get(SOUND_THREAD)

    return ask


def parts(now: float, /) -> list[Part]:
    return [Part("stall.sound", SOUND_S, sound(), now)]
