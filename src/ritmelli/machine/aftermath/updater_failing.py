"""For how many days the app has seen the update task fail. The state of the task keeps
only its last round, and a count of the setups of each version that ended without it."""

import hashlib
import json
from datetime import datetime, timedelta

from ritmelli import diagnostics
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Opening, reads
from ritmelli.machine.aftermath.updater import about_installed, newer, read_state
from ritmelli.machine.build import build

UNDER_WAY = ("baixando", "instalando")


def _digest(told: bytes, /) -> str:
    return hashlib.sha256(told).hexdigest()


@reads("updater_failing")
def updater_failing(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark is a digest of the state, the version of the app, when the first
    failed round was, and a digest of each failed setup already told. The days end with
    a round that went well or another version of the app. A round under way tells
    neither, and one that offers again a setup that failed cures nothing. The task
    clears its counts when a setup of its own goes well and changes `instalada` then, so
    an equal count after that is another setup. A damaged state is for the reader
    `updater` to tell."""
    if (built := build()) is None:
        return bookmark
    try:
        left = read_state(opening)
        state = json.loads(left)
    except (OSError, ValueError):
        return bookmark
    match bookmark:
        case [last, app, int() | None as since, list(told)]:
            since = since if app == built.version else None
        case _:
            last, since, told = None, None, list[Json]()
    digest = _digest(left)
    if digest == last:
        return bookmark
    counts: dict[str, int] = state.get("falhas") or {}
    failed = {each: n for each, n in counts.items() if newer(each, built.version)}
    setups: list[Json] = [
        _digest(f"{state.get('instalada')} {each} {n}".encode())
        for each, n in failed.items()
    ]
    wrong, offer = state.get("erro") is not None, state.get("nova")
    another = any(each not in told for each in setups)
    if another or (wrong and not about_installed(state, built.version)):
        ended = int(datetime.fromisoformat(state["quando"]).timestamp())
        since = ended if since is None else min(since, ended)
        days, count = timedelta(seconds=ended - since).days, sum(failed.values())
        diagnostics.reason("updater.failing", days=days, setups_failed=count)
    elif not (wrong or state["estado"] in UNDER_WAY):
        since = since if offer and offer["versao"] in failed else None
    return [digest, built.version, since, setups]
