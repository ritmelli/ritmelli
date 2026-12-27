"""Only the log of a setup that the update task started says what went wrong, and the
state of the task names it. A line can hold a folder or the name of the user, so all
that leaves the log is which line of ours it has, and the exit code of the setup."""

import hashlib
import json
import re
from pathlib import Path
from typing import LiteralString

from ritmelli import diagnostics
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Opening, follow, lines, reads
from ritmelli.machine.aftermath.updater import read_state
from ritmelli.machine.installed import UPDATE_FOLDER
from ritmelli.update import run_state

NAME = re.compile(re.escape(run_state.LOG).replace(r"\{\}", r"[0-9]+\.[0-9]+\.[0-9]+"))
TIME = rb"(?m)^[0-9-]{10} [0-9:.]{12}   "
OURS: dict[LiteralString, re.Pattern[bytes]] = {
    "setup.voices_not_downloaded": re.compile(TIME + rb"voices: not downloaded: "),
    "setup.unprotected_folder": re.compile(TIME + rb"unprotected folder: "),
    "setup.mic_filter_failed": re.compile(
        TIME + rb"mic filter: the setup exits with (?P<exit>[0-9]+)\r\n"
    ),
}


def _named(opening: Opening, /) -> Path | None:
    """A damaged state names no log, and the reader `updater` tells the damage."""
    try:
        name = json.loads(read_state(opening)).get("log")
    except (OSError, ValueError, AttributeError):
        return None
    folder = opening.app / UPDATE_FOLDER
    return folder / name if isinstance(name, str) and NAME.fullmatch(name) else None


@reads("setup_log")
def setup_log(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark is a digest of the first line, which holds the time the setup began,
    and the one of `follow`, which alone would take a second setup of the same version,
    in the same file again, for the first. With no bookmark, the log is still the one of
    the last setup, so all of it is read. No setup renames its log to a copy."""
    log = _named(opening)
    if log is None or not log.exists():
        return bookmark
    first = next(lines(log, opening.stopped), b"")
    if not first.endswith(b"\n"):
        return bookmark
    began = hashlib.sha256(first).hexdigest()
    match bookmark:
        case [kept, place] if kept == began:
            pass
        case _:
            place = []
    found = dict[LiteralString, dict[str, int]]()

    def find(block: bytes) -> None:
        for code, shape in OURS.items():
            for ours in shape.finditer(block):
                found[code] = {name: int(n) for name, n in ours.groupdict().items()}

    place = follow(log, log.with_name(f"{log.name}.1"), place, opening.stopped, find)
    for code, numbers in found.items():
        diagnostics.reason(code, **numbers)
    return [began, place]
