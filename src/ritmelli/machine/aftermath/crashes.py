"""Windows logs each program that crashes in native code, which leaves no error of
Python. This reader tells the crashes of the app, of audiodg.exe, which runs the filter,
and of the programs that come with the app. A child of the app is ritmelli.exe too, and
it tells it as the app. It names no module yet."""

import contextlib
import math
import time
from collections import deque
from datetime import UTC, datetime
from itertools import chain, takewhile
from pathlib import Path, PureWindowsPath
from typing import LiteralString, NamedTuple
from zlib import crc32

from ritmelli import diagnostics
from ritmelli.diagnostics.journal import PULSE_S
from ritmelli.kernel.codec import Json
from ritmelli.machine import windows_log
from ritmelli.machine.aftermath.readers import Opening, reads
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


def _since_the_run_before() -> tuple[float, float]:
    """The first and the last time a crash since the start of that run can have. An old
    one whose time is still to come is past the last. With a start line that is damaged,
    or past the last sign of life since the clock of the PC went back, the first is
    PULSE_S before that sign, so the crash that ended the run is still in. The other
    threads of the run go on while Windows logs that crash, so that sign can come before
    it or after it. With no previous run, both bounds are infinite."""
    if not (before := diagnostics.previous()):
        return math.inf, math.inf
    alive = before.last_alive
    began = alive - PULSE_S
    with contextlib.suppress(LookupError, TypeError, ValueError):
        at = (datetime.fromisoformat(before.start["at"]) - EPOCH).total_seconds()
        began = at if at <= alive else began
    return began, max(time.time(), alive + PULSE_S)


@reads("crashes")
def crashes(opening: Opening, bookmark: Json, /) -> Json:
    """An event is new until the one read last comes. Its number and its time together
    tell it, since the clock of the PC can go back and the numbers of the log can begin
    again. A log that no longer holds it is all new. With no good bookmark, what came
    since the run before this one began is new, also what a damaged one had told: twice
    is better than never. The oldest comes first, up to MOST, and the next read goes on
    from there."""
    found = windows_log.events(SOURCE, CRASHED, opening.stopped)
    newest = next(found, None)
    last: list[Json] | None = None
    if isinstance(bookmark, list) and _bookmark(*bookmark[:-1]) == bookmark:
        last = bookmark[:-1]
    listed = chain((newest,) if newest else (), found)
    new = takewhile(lambda each: [each.record, each.at] != last, listed)
    ours = filter(None, (_crash(each, opening.app) for each in new))
    if last is None:
        began, until = _since_the_run_before()
        if began == math.inf:
            ours = ()
        else:
            ours = (each for each in ours if began <= each.logged.at <= until)
    told = deque(ours, MOST)
    for _, process, exception, pid in reversed(told):
        opens = process in ("app", "system")
        diagnostics.crash(process, None, opens=opens, exception=exception, pid=pid)
    end = told[0].logged if len(told) == MOST else newest
    return _bookmark(*((end.record, end.at) if end else ()))
