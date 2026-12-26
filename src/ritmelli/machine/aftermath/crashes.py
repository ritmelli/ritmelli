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
WITH_THE_APP: dict[str, LiteralString] = {"ffmpeg.exe": "ffmpeg", "deno.exe": "deno"}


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
        name, _, _, _, _, _, exception, _, pid, *others = logged.texts
        inside = PureWindowsPath(*others[1:2]).is_relative_to(PureWindowsPath(app))
        ours = ANYWHERE | WITH_THE_APP if inside else ANYWHERE
        if process := ours.get(name.lower()):
            by_task = process == "app" and logged.account == SYSTEM
            named = "system" if by_task else process
            crash = Crash(logged, named, int(exception, 16), int(pid, 16))
    return crash


def _since_the_run_before(crash: Crash, /) -> bool:
    """From the start of that run to now, so an old crash whose time is still to come is
    not new. The crash of that run itself goes by its pid: its time misleads when the
    clock changed after the run began, and its start line can come back damaged."""
    if not (before := diagnostics.previous()):
        return False
    began = math.inf
    with contextlib.suppress(LookupError, TypeError, ValueError):
        began = (datetime.fromisoformat(before.start["at"]) - EPOCH).total_seconds()
    itself = crash.process == "app" and crash.pid == before.start.get("pid")
    return itself or began <= crash.logged.at <= time.time()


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
        ours = filter(_since_the_run_before, ours)
    told = deque(ours, MOST)
    for _, process, exception, pid in reversed(told):
        opens = process in ("app", "system")
        diagnostics.crash(process, None, opens=opens, exception=exception, pid=pid)
    end = told[0].logged if len(told) == MOST else newest
    return _bookmark(*((end.record, end.at) if end else ()))
