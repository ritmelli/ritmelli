"""A round of the update task leaves its time in the state, also when it fails. A task
that was deleted or turned off leaves no error, only a time that grows old."""

import time
from calendar import timegm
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
OLD_DAYS = Constant(2.0, "days", why="A PC that is on has a round every 4 hours.")
IN_A_ROW = 4
NEXT_S = Constant(
    720.0, "s", why="Past EVERY_S of `start` by 2 minutes: a later read had a sleep."
)

clock = time.time
_old = deque[tuple[int, tuple[int, Opening]]](maxlen=IN_A_ROW)


def _last_round(folder: Path, /) -> int:
    """In seconds of the local clock, since the state has no zone."""
    if (folder / run_state.NAME).stat().st_size > MOST_BYTES:
        raise ValueError
    written = run_state.read(folder).get("quando")
    if not isinstance(written, str):
        raise ValueError
    return timegm(datetime.fromisoformat(written).timetuple())


@reads("updater_silent")
def updater_silent(opening: Opening, bookmark: Json, /) -> Json:
    """A PC that was off or asleep had no round either, and it can take minutes to start
    one once it is back. So the same old time has to be there in IN_A_ROW reads of one
    opening of the app, each within NEXT_S of the one before. The bookmark is the time
    and the days it told: a stop is told once for each day it lasts. A state with no
    time is no stop, and one that is damaged is for the reader `updater` to tell."""
    now = timegm(time.localtime(clock()))
    try:
        last = _last_round(opening.app / UPDATE_FOLDER)
    except (OSError, ValueError):
        return bookmark
    if now - last <= OLD_DAYS * DAY_S:
        return bookmark
    _old.append((now, (last, opening)))
    in_a_row = len(_old) == IN_A_ROW and all(
        before < at <= before + NEXT_S and same == other
        for (before, same), (at, other) in pairwise(_old)
    )
    days = (now - last) // DAY_S
    if not in_a_row or bookmark == [last, days]:
        return bookmark
    diagnostics.reason("updater.silent", days=days)
    return [last, days]
