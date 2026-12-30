"""Report only known codes and exit numbers. The setup log can name the user."""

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
    """A new start time in the first line resets both the place and the codes already
    told. Another setup of the same version can reuse the same file."""
    log = _named(opening)
    if log is None or not log.exists():
        return bookmark
    first = next(lines(log, opening.stopped), b"")
    if not first.endswith(b"\n"):
        return bookmark
    began = hashlib.sha256(first).hexdigest()
    match bookmark:
        case [kept, place, *codes] if kept == began:
            told = [code for code in OURS if code in codes]
        case _:
            place, told = [], []
    found = dict[LiteralString, dict[str, int]]()

    def find(block: bytes) -> None:
        for code, shape in OURS.items():
            for ours in shape.finditer(block):
                found[code] = {name: int(n) for name, n in ours.groupdict().items()}

    place = follow(log, log.with_name(f"{log.name}.1"), place, opening.stopped, find)
    for code, numbers in found.items():
        if code not in told:
            diagnostics.reason(code, **numbers)
            told.append(code)
    return [began, place, *told]
