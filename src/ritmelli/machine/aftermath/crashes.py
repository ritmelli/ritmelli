"""Windows logs each program that crashes in native code, which leaves no error of
Python. This reader tells the crashes of ritmelli.exe and of audiodg.exe, which runs the
filter. A child of the app and a task are ritmelli.exe too, and it tells them all as the
app. It names no module yet."""

import contextlib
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


def _bookmark(*last: Json) -> Json:
    """The number of the event read last and its time, nothing for an empty log, and a
    sum of them, since a damaged number still reads as a number."""
    return [*last, crc32(f"{last}".encode())]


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
    """An event is new until the one read last comes. Its number and its time together
    tell it, since the clock of the PC can go back and the numbers of the log can begin
    again. A log that no longer holds it is all new. With no good bookmark, only what
    comes from now on is new. The oldest comes first."""
    found = windows_log.events(SOURCE, CRASHED, opening.stopped)
    newest = next(found, None)
    end = (newest.record, newest.at) if newest else ()
    last: list[Json] = [*end]
    if isinstance(bookmark, list) and _bookmark(*bookmark[:-1]) == bookmark:
        last = bookmark[:-1]
    listed = chain((newest,) if newest else (), found)
    new = takewhile(lambda each: [each.record, each.at] != last, listed)
    for process, exception, pid in reversed([*filter(None, map(_crash, new))]):
        opens = process == "app"
        diagnostics.crash(process, None, opens=opens, exception=exception, pid=pid)
    return _bookmark(*end)
