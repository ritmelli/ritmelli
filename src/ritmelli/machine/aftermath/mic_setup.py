"""The mic setup has no journal. It saves a result when it starts and when it ends."""

import hashlib
import json
from datetime import UTC, datetime
from itertools import islice
from typing import Any

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import LONGEST, Opening, lines, reads
from ritmelli.machine.aftermath.updater import MOST_BYTES
from ritmelli.machine.installed import FILTER_LOG
from ritmelli.machine.mic_setup import RESULT

LONGEST_S = Constant(300.0, "s", why="Windows ends the mic task that runs past it.")


def _told(result: Any, /) -> bool:
    """Wait only for a recent start. The clock may have moved back since then."""
    match result:
        case {"ended": False, "at": at, "by_task": bool(by_task)}:
            age = datetime.now(UTC) - datetime.fromisoformat(at)
            if abs(age.total_seconds()) < LONGEST_S:
                return False
            diagnostics.reason("mic_setup.did_not_end", by_task=by_task)
        case {
            "ok": bool(ok),
            "by_task": bool(task),
            "failed_microphones": int(failed),
            "faults": faults,
        }:
            whole = [diagnostics.passed("mic_check", each) for each in faults]
            if not ok:
                whole.append(diagnostics.passed("mic_setup", result.get("fault")))
                diagnostics.reason("mic_setup.failed", by_task=task, microphones=failed)
            if not all(whole):
                raise ValueError
        case _:
            raise ValueError
    return True


@reads("mic_setup")
def mic_setup(opening: Opening, bookmark: Json, /) -> Json:
    """The digest includes the start time. Even a damaged result is told once.
    The file is one line with no end, cut at MOST_BYTES."""
    file = (opening.app / FILTER_LOG).parents[1] / RESULT
    try:
        told = b"".join(islice(lines(file, opening.stopped), MOST_BYTES // LONGEST))
    except FileNotFoundError:
        return bookmark
    digest = hashlib.sha256(told).hexdigest()
    if digest == bookmark:
        return bookmark
    try:
        return digest if _told(json.loads(told)) else bookmark
    except (TypeError, ValueError) as error:
        diagnostics.fault(error, "aftermath.mic_setup")
        return digest
