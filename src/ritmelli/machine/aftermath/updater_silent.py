"""A round of the update task leaves its time in the state, also when it fails. A task
that was deleted or turned off leaves no error, only a time that grows old."""

import json
import time
from collections import deque
from datetime import datetime
from itertools import pairwise
from pathlib import Path

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Opening, reads
from ritmelli.machine.aftermath.updater import MOST_BYTES
from ritmelli.machine.installed import UPDATE_FOLDER
from ritmelli.update import run_state

DAY_S = 86400
OLD_DAYS = Constant(2.0, "days", why="A PC that is on has several rounds a day.")
IN_A_ROW = 4
NEXT_S = Constant(720.0, "s", why="Past EVERY_S of `start`: a later read had a sleep.")

clock = time.time
_old = deque[tuple[float, datetime]](maxlen=IN_A_ROW)


def _last_round(folder: Path, /) -> datetime:
    """The update task swaps the whole file at once, which Windows refuses while it is
    open here. So it is measured by what is read, and decoded once it closes."""
    with (folder / run_state.NAME).open("rb") as file:
        state = file.read(MOST_BYTES + 1)
    if len(state) > MOST_BYTES:
        raise ValueError
    match json.loads(state):
        case {"quando": str(written)}:
            return datetime.fromisoformat(written)
        case _:
            raise ValueError


@reads("updater_silent")
def updater_silent(opening: Opening, bookmark: Json, /) -> Json:
    """A PC that was off or asleep had no round either, and it can take minutes to start
    one once it is back. So the same old time has to be there in IN_A_ROW reads of one
    opening of the app, with no other read between them and each within NEXT_S of the
    one before. The bookmark is the time and the days it told: a stop is told once for
    each day it lasts, also on a PC whose clock or time zone goes back. The time is as
    the state has it, with no zone. A state with no time is no stop, and a damaged one
    is for the reader `updater` to tell."""
    now = clock()
    try:
        last = _last_round(opening.app / UPDATE_FOLDER)
        age_s = now - last.timestamp()
        if age_s <= OLD_DAYS * DAY_S:
            raise ValueError
    except (OSError, ValueError):
        _old.clear()
        return bookmark
    _old.append((now, last))
    in_a_row = len(_old) == IN_A_ROW and all(
        before < at <= before + NEXT_S and same == other
        for (before, same), (at, other) in pairwise(_old)
    )
    if not in_a_row:
        return bookmark
    stop, days = last.isoformat(), int(age_s // DAY_S)
    match bookmark:
        case [told, int(most)] if told == stop and most >= days:
            return bookmark
        case _:
            diagnostics.reason("updater.silent", days=days)
            return [stop, days]
