"""Windows logs each program that crashes in native code, which leaves no error of
Python. This reader tells the crashes of the app, of audiodg.exe, which runs the filter,
and of the programs that come with the app. A child of the app is ritmelli.exe too, and
it tells it as the app. It names no module yet."""

import contextlib
import time
from collections import deque
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from itertools import chain
from pathlib import Path, PureWindowsPath
from typing import LiteralString, NamedTuple
from zlib import crc32

from ritmelli import diagnostics
from ritmelli.diagnostics.journal import PULSE_S
from ritmelli.kernel.codec import Json
from ritmelli.machine import windows_log
from ritmelli.machine.aftermath.readers import Opening, Retry, reads
from ritmelli.machine.protected_folder import SYSTEM
from ritmelli.machine.windows_log import Logged

SOURCE = "Application Error"
CRASHED = 1000
MOST = 200
EPOCH = datetime.fromtimestamp(0, UTC)
ANYWHERE: dict[str, LiteralString] = {"ritmelli.exe": "app", "audiodg.exe": "filter"}
IN_THE_APP: dict[str, LiteralString] = {
    **ANYWHERE,
    "ffmpeg.exe": "ffmpeg",
    "deno.exe": "deno",
}


class Crash(NamedTuple):
    logged: Logged
    process: LiteralString
    exception: int
    pid: int


def _bookmark(*last: Json) -> Json:
    """The number of the event read last and its time, nothing for an empty log, and a
    sum of them, since a damaged number still reads as a number."""
    return [*last, crc32(f"{last}".encode())]


class Window(NamedTuple):
    """Only events through the newest of the first read have to fit these bounds."""

    began: float
    until: float
    through: list[Json]

    def save(self, *last: Json) -> Json:
        return _bookmark(*last, [self.began, self.until, *self.through])


def _crash(logged: Logged, app: Path, /) -> Crash | None:
    """None for a program that is not ours, and for an event out of form. A task of ours
    runs as SYSTEM, and only the account tells it from the app."""
    crash = None
    with contextlib.suppress(ValueError):
        name, _, _, _, _, _, exception, _, pid, _, path, *_ = logged.texts
        inside = PureWindowsPath(path).is_relative_to(app)
        if process := (IN_THE_APP if inside else ANYWHERE).get(name.lower()):
            by_task = process == "app" and logged.account == SYSTEM
            named = "system" if by_task else process
            crash = Crash(logged, named, int(exception, 16), int(pid, 16))
    return crash


def _resume(bookmark: Json) -> tuple[list[Json] | None, Window | None]:
    """The last event told and any window still to finish. None for the last event
    means to skip the whole log on this first run. If even its newest event cannot
    be read, the retry starts at the time of this attempt.

    A damaged start line or a clock that went back leaves the last sign of life.
    Windows can log the crash that ended the run on either side of that sign."""
    if isinstance(bookmark, list) and _bookmark(*bookmark[:-1]) == bookmark:
        match bookmark[:-1]:
            case [*last, [float(began), float(until), *through]]:
                return last, Window(began, until, through)
            case last:
                return last, None
    if not (before := diagnostics.previous()):
        now = time.time()
        return None, Window(now, now, [])
    alive = before.last_alive
    began = alive - PULSE_S
    with contextlib.suppress(LookupError, TypeError, ValueError):
        at = (datetime.fromisoformat(before.start["at"]) - EPOCH).total_seconds()
        began = at if at <= alive else began
    return [], Window(began, alive + PULSE_S, [])


def _new(
    events: Iterable[Logged], last: list[Json], window: Window | None
) -> Iterator[Logged]:
    initial = False
    for each in events:
        position = [each.record, each.at]
        if position == last:
            break
        if window:
            if position == window.through:
                initial = True
            if initial and not window.began <= each.at <= window.until:
                continue
        yield each


@reads("crashes")
def crashes(opening: Opening, bookmark: Json, /) -> Json | Retry:
    """An event is new until the one read last comes. Its number and its time together
    tell it, since the clock of the PC can go back and the numbers of the log can begin
    again. A log that no longer holds it is all new. With no good bookmark, what came
    since the run before this one began is new, also what a damaged one had told: twice
    is better than never. The oldest comes first, up to MOST, and the next read goes on
    from there."""
    last, window = _resume(bookmark)
    try:
        found = windows_log.events(SOURCE, CRASHED, opening.stopped)
        if not (newest := next(found, None)):
            return _bookmark()
        if last is None:
            return _bookmark(newest.record, newest.at)
        if window and not window.through:
            through: list[Json] = [newest.record, newest.at]
            window = Window(window.began, max(time.time(), window.until), through)
        new = _new(chain((newest,), found), last, window)
        ours = filter(None, (_crash(each, opening.app) for each in new))
        told = deque(ours, MOST)
    except OSError as error:
        if last or not window:
            raise
        return Retry(window.save(), error)
    for _, process, exception, pid in reversed(told):
        opens = process in ("app", "system")
        diagnostics.crash(process, None, opens=opens, exception=exception, pid=pid)
    if len(told) == MOST:
        end = told[0].logged
        return (window.save if window else _bookmark)(end.record, end.at)
    return _bookmark(newest.record, newest.at)
