"""Windows logs each program that crashes in native code, which leaves no error of
Python. This reader tells the crashes of ritmelli.exe and of audiodg.exe, which runs the
filter. A child of the app and a task are ritmelli.exe too, and it tells them all as the
app. It names no module yet."""

import contextlib
import time
from itertools import chain, takewhile
from typing import LiteralString
from zlib import crc32

from ritmelli import diagnostics
from ritmelli.kernel.codec import Json
from ritmelli.machine import windows_log
from ritmelli.machine.aftermath.readers import Opening, reads
from ritmelli.machine.windows_log import Logged

SOURCE = "Application Error"
CRASHED = 1000
PROGRAMS: dict[str, LiteralString] = {"ritmelli.exe": "app", "audiodg.exe": "filter"}


def _bookmark(record: int, at: float, /) -> Json:
    """The number of the last event read, its time, and a sum of the two, since a
    damaged number still reads as a number."""
    return [record, at, crc32(f"{record} {at}".encode())]


def _read(bookmark: Json, newest: Logged | None, /) -> tuple[int, float]:
    """With no good bookmark, only what comes from now on is new. An old event can hold
    a time still to come, from before the clock of the PC was put back."""
    match bookmark:
        case [int(record), float(at), _] if _bookmark(record, at) == bookmark:
            return record, at
        case _:
            return (newest.record, newest.at) if newest else (0, time.time())


def _crash(logged: Logged, /) -> tuple[LiteralString, int, int] | None:
    """The process, the exception and the pid. None for a program that is not ours, and
    for an event out of form."""
    crash = None
    with contextlib.suppress(ValueError):
        name, _, _, _, _, _, exception, _, pid, *_ = logged.texts
        if process := PROGRAMS.get(name.lower()):
            crash = process, int(exception, 16), int(pid, 16)
    return crash


@reads("crashes")
def crashes(opening: Opening, bookmark: Json, /) -> Json:
    """An event is new by its number, also after the clock of the PC goes back, or by
    its time, also after the numbers of the log begin again. The oldest comes first."""
    found = windows_log.events(SOURCE, CRASHED, opening.stopped)
    newest = next(found, None)
    record, at = _read(bookmark, newest)
    listed = chain((newest,) if newest else (), found)
    new = takewhile(lambda each: each.record > record or each.at > at, listed)
    for process, exception, pid in reversed([*filter(None, map(_crash, new))]):
        opens = process == "app"
        diagnostics.crash(process, None, opens=opens, exception=exception, pid=pid)
    return _bookmark(newest.record, newest.at) if newest else _bookmark(record, at)
