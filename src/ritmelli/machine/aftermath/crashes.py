"""Windows logs each program that crashes in native code, which leaves no error of
Python. This reader tells the crashes of the app, of audiodg.exe, which runs the filter,
and of the programs that come with the app. A child of the app is ritmelli.exe too, and
the journal says which one it was. It names no module yet."""

import contextlib
import json
import math
import time
from collections import deque
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from itertools import chain
from pathlib import Path, PureWindowsPath
from typing import LiteralString, NamedTuple
from zlib import crc32

from ritmelli import diagnostics
from ritmelli.diagnostics.journal import FILE, PULSE_S
from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json
from ritmelli.machine import windows_log
from ritmelli.machine.aftermath.readers import Opening, Retry, Stopped, follow, reads
from ritmelli.machine.protected_folder import SYSTEM
from ritmelli.machine.windows_log import Logged
from ritmelli.ports.process.child import PROCESS_OF, broke

SOURCE = "Application Error"
CRASHED = 1000
MOST = 200
EPOCH = datetime.fromtimestamp(0, UTC)
FROM_1601_TO_1970_S = 11_644_473_600
WAIT_S = Constant(60.0, "s", why="A child that crashed leaves its line a bit later.")
APART_S = Constant(1.0, "s", why="Windows and the journal time one opening apart.")
CHILDREN: dict[str, LiteralString] = {name: name for name in PROCESS_OF.values()}
ANYWHERE: dict[str, LiteralString] = {"ritmelli.exe": "app", "audiodg.exe": "filter"}
IN_THE_APP: dict[str, LiteralString] = {
    **ANYWHERE,
    "ffmpeg.exe": "ffmpeg",
    "deno.exe": "deno",
}


class Crash(NamedTuple):
    logged: Logged
    process: LiteralString
    opens: bool
    exception: int
    pid: int
    opened_at: float


class Ran(NamedTuple):
    """A process of the app that is in the journal: the app, by its start line, or a
    child that ended badly. A child that broke by itself already opened a report."""

    process: LiteralString
    pid: int
    opened_at: float
    reported: bool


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


def _seconds(at: str, /) -> float:
    return (datetime.fromisoformat(at) - EPOCH).total_seconds()


def _opened_at(count: str, /) -> float:
    """Windows counts each 100 ns since 1601. No process fits a count out of form."""
    opened_at = math.nan
    with contextlib.suppress(ValueError):
        opened_at = int(count, 16) / 1e7 - FROM_1601_TO_1970_S
    return opened_at


def _crash(logged: Logged, app: Path, /) -> Crash | None:
    """None for a program that is not ours, and for an event out of form. A task of ours
    runs as SYSTEM, and only the account tells it from the app."""
    crash = None
    with contextlib.suppress(ValueError):
        name, _, _, _, _, _, exception, _, pid, opened, path, *_ = logged.texts
        inside = PureWindowsPath(path).is_relative_to(app)
        if process := (IN_THE_APP if inside else ANYWHERE).get(name.lower()):
            by_task = process == "app" and logged.account == SYSTEM
            crash = Crash(
                logged,
                "system" if by_task else process,
                process == "app",
                int(exception, 16),
                int(pid, 16),
                _opened_at(opened),
            )
    return crash


def _ran(line: bytes, /) -> Ran | None:
    """Only the start line of a run has a pid of its own, and only the line of a child
    has one next to an exit code. Its other numbers say which time limit ended it, and
    then it opened no report. None for a line that a power cut damaged."""
    ran = None
    with contextlib.suppress(LookupError, TypeError, ValueError):
        match json.loads(line):
            case {"pid": pid, "at": at}:
                ran = Ran("app", pid, _seconds(at), False)
            case {
                "process": name,
                "at": at,
                "numbers": {"pid": pid, "exit": code, "seconds": lived, **limit},
            }:
                reported = broke(code) and not limit
                ran = Ran(CHILDREN[name], pid, _seconds(at) - lived, reported)
            case _:
                pass
    return ran


def _journaled(opening: Opening, told: Iterable[Crash], /) -> dict[int, list[Ran]]:
    """What the journal and its copy hold of each pid of a crash of ritmelli.exe. With
    none, they are not read."""
    journaled = {each.pid: list[Ran]() for each in told if each.process == "app"}

    def keep(lines: bytes) -> None:
        for ran in filter(None, map(_ran, lines.splitlines())):
            if ran.pid in journaled:
                journaled[ran.pid].append(ran)

    if journaled:
        log = opening.logs / FILE
        follow(log, log.with_name(f"{FILE}.previous"), [], opening.stopped, keep)
    return journaled


def _named(
    told: Iterable[Crash], journaled: dict[int, list[Ran]], /
) -> Iterator[Crash]:
    """Gives each its process, down to the first that the journal may name only later.
    Windows gives a pid again, so the process also has to open between the opening and
    the end that Windows logged. Two can fit after the clock went back, and then one
    that opened no report comes first: a report twice is better than none."""
    for crash in told:
        if crash.process == "app":
            first, last = crash.opened_at - APART_S, crash.logged.at + APART_S
            same = journaled[crash.pid]
            fit = [each for each in same if first <= each.opened_at <= last]
            if fit:
                ran = min(fit, key=lambda each: each.reported)
                crash = crash._replace(process=ran.process, opens=not ran.reported)
            elif abs(time.time() - crash.logged.at) < WAIT_S:
                return
        yield crash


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
    is better than never. The oldest comes first, up to MOST or to one that waits for
    the journal to name it, and the next read goes on from there."""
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
        named = [*_named(reversed(told), _journaled(opening, told))]
    except (OSError, Stopped) as error:
        if last or not window:
            raise
        return Retry(window.save(), error)
    for logged, process, opens, exception, pid, _ in named:
        diagnostics.crash(process, None, opens=opens, exception=exception, pid=pid)
        last = [logged.record, logged.at]
    if len(named) == len(told) < MOST:
        return _bookmark(newest.record, newest.at)
    return (window.save if window else _bookmark)(*last)
