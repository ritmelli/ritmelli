"""The mic setup runs as administrator or as SYSTEM and has no journal. It saves how it
went next to the filter, once as it starts and once as it ends."""

import json
from datetime import UTC, datetime
from typing import Any

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Opening, changed, reads
from ritmelli.machine.mic_setup import RESULT, filter_folder

LONGEST_S = Constant(300.0, "s", why="Windows ends the mic task that runs past it.")


def _told(result: Any, /) -> bool:
    """False, with nothing told, for a mic setup that may still run. An `at` that far in
    the future is of a clock set back since, which tells no age."""
    match result:
        case {"ended": False, "at": at, "by_task": bool(by_task)}:
            age = datetime.now(UTC) - datetime.fromisoformat(at)
            if abs(age.total_seconds()) < LONGEST_S:
                return False
            diagnostics.reason("mic_setup.did_not_end", by_task=by_task)
        case {
            "ok": bool(ok),
            "by_task": bool(by_task),
            "failed_microphones": int(failed),
            "faults": faults,
        }:
            whole = [diagnostics.passed("mic_check", each) for each in faults]
            if not ok:
                whole.append(diagnostics.passed("mic_setup", result.get("fault")))
                numbers = {"by_task": by_task, "microphones": failed}
                diagnostics.reason("mic_setup.failed", **numbers)
            if not all(whole):
                raise ValueError
        case _:
            raise ValueError
    return True


@reads("mic_setup")
def mic_setup(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark is a digest of the whole result, which holds the time it began. One
    that is not whole tells its error once too: the next mic setup can be months away.
    Only one that cannot be read, such as one too large, tells it at each opening."""
    new = changed(filter_folder(opening.app) / RESULT, bookmark)
    if new is None:
        return bookmark
    digest, told = new
    try:
        return digest if _told(json.loads(told)) else bookmark
    except (TypeError, ValueError) as error:
        diagnostics.fault(error, "aftermath.mic_setup")
        return digest
