"""Windows logs each program that crashes in native code, which leaves no error of
Python. This reader tells the crashes of the app, of audiodg.exe, which runs the filter,
and of the programs that come with the app. A child of the app is ritmelli.exe too, and
only the journal tells which one it was. It names no module yet."""

import contextlib
import json
import math
import time
from collections import defaultdict, deque
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from itertools import chain
from pathlib import Path, PureWindowsPath
from threading import Event
from typing import LiteralString, NamedTuple
from zlib import crc32

from ritmelli import diagnostics
from ritmelli.diagnostics.journal import FILE, PULSE_S
from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json
from ritmelli.machine import windows_log
from ritmelli.machine.aftermath.readers import Opening, Retry, lines, reads
from ritmelli.machine.protected_folder import SYSTEM
from ritmelli.machine.windows_log import Logged
from ritmelli.ports.process.child import PROCESS_OF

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
CHILDREN = tuple(PROCESS_OF.values())
TICKS_IN_1_S = 10_000_000
FROM_1601_TO_1970_S = 11_644_473_600
SLACK_S = Constant(
    1.0, "s", why="The start of a child, counted back from its line, is off by less."
)
SETTLED_S = Constant(
    60.0, "s", why="Windows logs the crash of a child before the child has its line."
)


class Crash(NamedTuple):
    logged: Logged
    process: LiteralString
    exception: int
    pid: int
    began: float


class Life(NamedTuple):
    """A process of ritmelli.exe that the journal names: about when it began, and
    whether the record of its end opens a report."""

    process: LiteralString
    pid: int
    began: float
    opens: bool


def _bookmark(*last: Json) -> Json:
    """Checksum the optional last event position and any unfinished recovery window."""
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
        name, _, _, _, _, _, exception, _, pid, ticks, path, *_ = logged.texts
        inside = PureWindowsPath(path).is_relative_to(app)
        if process := (IN_THE_APP if inside else ANYWHERE).get(name.lower()):
            by_task = process == "app" and logged.account == SYSTEM
            named = "system" if by_task else process
            began = math.inf
            with contextlib.suppress(ValueError, OverflowError):
                began = int(ticks, 16) / TICKS_IN_1_S - FROM_1601_TO_1970_S
            crash = Crash(logged, named, int(exception, 16), int(pid, 16), began)
    return crash


def _seconds(at: str, /) -> float:
    """TypeError for a time with no zone, which only a damaged line has."""
    return (datetime.fromisoformat(at) - EPOCH).total_seconds()


def _life(line: bytes, /) -> Life | None:
    """The app has its line as it starts, and a child only once it ended, with the
    seconds it lived. None for a line of anything else, and for a damaged one."""
    life = None
    with contextlib.suppress(ValueError, TypeError, RecursionError, OverflowError):
        match json.loads(line):
            case {"kind": "start", "at": at, "pid": int(pid)}:
                life = Life("app", pid, _seconds(at), opens=False)
            case {
                "kind": "child",
                "at": at,
                "opens": opens,
                "process": name,
                "numbers": {"pid": int(pid), "seconds": lived},
            }:
                process = CHILDREN[CHILDREN.index(name)]
                life = Life(process, pid, _seconds(at) - lived, opens)
            case _:
                pass
    return life


def _lives(logs: Path, stopped: Event, /) -> dict[int, list[Life]]:
    """By pid. The copy is read last, since the journal can turn the file into it
    meanwhile."""
    lives = defaultdict[int, list[Life]](list)
    for name in (FILE, f"{FILE}.previous"):
        with contextlib.suppress(FileNotFoundError):
            for line in lines(logs / name, stopped):
                if b'"pid"' in line and (life := _life(line)):
                    lives[life.pid].append(life)
    return lives


def _named(
    crash: Crash, lives: dict[int, list[Life]], /
) -> tuple[LiteralString, bool] | None:
    """The process, and whether its crash opens a report: not that of a child whose own
    record opened one. Windows gives a pid again after a process ends, so a life is of
    the crash only when it began while that program ran. None while the line of a child
    can still come. After that it is the app, which can crash before its start line."""
    if crash.process != "app":
        return crash.process, crash.process == "system"
    for life in lives.get(crash.pid, ()):
        if crash.began - SLACK_S <= life.began <= crash.logged.at + SLACK_S:
            return life.process, not life.opens
    return None if abs(time.time() - crash.logged.at) < SETTLED_S else ("app", True)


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
        at = _seconds(before.start["at"])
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
    is better than never. The oldest comes first, up to MOST or to one whose process is
    not known yet, and the next read goes on from there."""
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
        of_the_app = any(crash.process == "app" for crash in told)
        lives = _lives(opening.logs, opening.stopped) if of_the_app else {}
    except OSError as error:
        if last or not window:
            raise
        return Retry(window.save(), error)
    save = window.save if window else _bookmark
    for crash in reversed(told):
        if (named := _named(crash, lives)) is None:
            return save(*last)
        process, opens = named
        numbers = {"exception": crash.exception, "pid": crash.pid}
        diagnostics.crash(process, None, opens=opens, **numbers)
        last = [crash.logged.record, crash.logged.at]
    if len(told) == MOST:
        return save(*last)
    return _bookmark(newest.record, newest.at)
