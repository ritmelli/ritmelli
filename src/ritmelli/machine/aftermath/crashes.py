"""Windows logs each program that crashes in native code, which leaves no error of
Python. This reader tells the crashes of the app, of audiodg.exe, which runs the filter,
and of the programs that come with the app. A child of the app is ritmelli.exe too, and
only the journal tells which one it was. It names no module yet."""

import contextlib
import json
import math
import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from threading import Event
from typing import LiteralString, NamedTuple
from zlib import crc32

from ritmelli import diagnostics
from ritmelli.diagnostics.journal import FILE, PULSE_S
from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json
from ritmelli.machine import windows_log
from ritmelli.machine.aftermath.readers import Opening, lines, reads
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
    """Its event, the one before it in the log, and when its program began."""

    logged: Logged
    before: Logged | None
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
    """The number of the event read last and its time, nothing for an empty log, and a
    sum of them, since a damaged number still reads as a number."""
    return [*last, crc32(f"{last}".encode())]


def _crash(logged: Logged, before: Logged | None, app: Path, /) -> Crash | None:
    """None for a program that is not ours, and for an event out of form. A task of ours
    runs as SYSTEM, and only the account tells it from the app."""
    crash = None
    with contextlib.suppress(ValueError):
        name, _, _, _, _, _, exception, _, pid, ticks, path, *_ = logged.texts
        inside = PureWindowsPath(path).is_relative_to(app)
        if process := (IN_THE_APP if inside else ANYWHERE).get(name.lower()):
            by_task = process == "app" and logged.account == SYSTEM
            named = "system" if by_task else process
            began = int(ticks, 16) / TICKS_IN_1_S - FROM_1601_TO_1970_S
            numbers = int(exception, 16), int(pid, 16)
            crash = Crash(logged, before, named, *numbers, began)
    return crash


def _seconds(at: str, /) -> float:
    """TypeError for a time with no zone, which only a damaged line has."""
    return (datetime.fromisoformat(at) - EPOCH).total_seconds()


def _life(line: bytes, /) -> Life | None:
    """The app has its line as it starts, and a child only once it ended, with the
    seconds it lived. None for a line of anything else, and for a damaged one."""
    life = None
    with contextlib.suppress(ValueError, TypeError, RecursionError):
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


def _since_the_run_before() -> tuple[float, float]:
    """The first and the last time a crash since the start of that run can have. An old
    one whose time is still to come is past the last. With a start line that is damaged,
    or past the last sign of life since the clock of the PC went back, the first is
    PULSE_S before that sign, so the crash that ended the run is still in. The other
    threads of the run go on while Windows logs that crash, so that sign can come before
    it or after it."""
    if not (before := diagnostics.previous()):
        return math.inf, math.inf
    alive = before.last_alive
    began = alive - PULSE_S
    with contextlib.suppress(LookupError, TypeError, ValueError):
        at = _seconds(before.start["at"])
        began = at if at <= alive else began
    return began, max(time.time(), alive + PULSE_S)


@reads("crashes")
def crashes(opening: Opening, bookmark: Json, /) -> Json:
    """An event is new until the one read last comes. Its number and its time together
    tell it, since the clock of the PC can go back and the numbers of the log can begin
    again. A log that no longer holds it is all new. With no good bookmark, what came
    since the run before this one began is new, also what a damaged one had told: twice
    is better than never. The oldest comes first, up to MOST or to one whose process is
    not known yet, and the next read goes on from there."""
    found = windows_log.events(SOURCE, CRASHED, opening.stopped)
    logged = newest = next(found, None)
    last: list[Json] | None = None
    began, until = -math.inf, math.inf
    if isinstance(bookmark, list) and _bookmark(*bookmark[:-1]) == bookmark:
        last = bookmark[:-1]
    else:
        began, until = _since_the_run_before()
    told = deque[Crash](maxlen=MOST)
    while logged and [logged.record, logged.at] != last:
        before = next(found, None)
        crash = _crash(logged, before, opening.app)
        if crash and began <= logged.at <= until:
            told.append(crash)
        logged = before
    of_the_app = any(crash.process == "app" for crash in told)
    lives = _lives(opening.logs, opening.stopped) if of_the_app else {}
    end = told[0].logged if len(told) == MOST else newest
    for crash in reversed(told):
        if (named := _named(crash, lives)) is None:
            end = crash.before
            break
        process, opens = named
        numbers = {"exception": crash.exception, "pid": crash.pid}
        diagnostics.crash(process, None, opens=opens, **numbers)
    return _bookmark(*((end.record, end.at) if end else ()))
