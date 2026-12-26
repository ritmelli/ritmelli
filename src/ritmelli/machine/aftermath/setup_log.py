"""A setup that the update task starts shows no window, and only its log says what went
wrong. The state of the task names the log of the last one. A line can hold a folder or
the name of the user, so all that leaves the log is which line of ours it has, and the
exit code of the setup."""

import hashlib
import re
from pathlib import Path
from typing import LiteralString

from ritmelli import diagnostics
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import MOST_BYTES, Opening, lines, reads
from ritmelli.machine.installed import UPDATE_FOLDER
from ritmelli.update import run_state

NAME = re.compile(r"instalador-[0-9]+\.[0-9]+\.[0-9]+\.log")
TIME = rb"[0-9-]{10} [0-9:.]{12}   "
OURS: dict[LiteralString, re.Pattern[bytes]] = {
    "setup.voices_not_downloaded": re.compile(TIME + rb"voices: not downloaded: "),
    "setup.unprotected_folder": re.compile(TIME + rb"unprotected folder: "),
    "setup.mic_filter_failed": re.compile(
        TIME + rb"mic filter: the setup exits with (?P<exit>[0-9]+)\r\n"
    ),
}


def _named(folder: Path, /) -> Path | None:
    """The log that the state names. A damaged state names none, and the reader
    `updater` tells the damage."""
    state = folder / run_state.NAME
    if not state.exists() or state.stat().st_size > MOST_BYTES:
        return None
    name = run_state.read(folder).get("log")
    return folder / name if isinstance(name, str) and NAME.fullmatch(name) else None


@reads("setup_log")
def setup_log(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark is a digest of the first line, which holds the time the setup began,
    and the place after the last whole line: a second setup of the same version writes
    the same file again, and one that still runs goes on with it. With None, the log is
    still the one of the last setup, so all of it is read."""
    file = _named(opening.app / UPDATE_FOLDER)
    if file is None or not file.exists():
        return bookmark
    first = next(lines(file, opening.stopped), b"")
    began, place = hashlib.sha256(first).hexdigest(), len(first)
    match bookmark:
        case [kept, int(read)] if kept == began:
            place = read
        case _:
            pass
    found = dict[LiteralString, dict[str, int]]()
    end = place
    for line in lines(file, opening.stopped, place):
        end += len(line)
        if line.endswith(b"\n"):
            place = end
            for code, shape in OURS.items():
                if ours := shape.match(line):
                    numbers = ours.groupdict().items()
                    found[code] = {name: int(number) for name, number in numbers}
    for code, numbers in found.items():
        diagnostics.reason(code, **numbers)
    return [began, place]
