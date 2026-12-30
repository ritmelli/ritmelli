"""For how many days the app has seen the update task fail. The state of the task keeps
only its last round, and a count of the setups of each version that ended without it."""

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any

from ritmelli import diagnostics
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath import updater
from ritmelli.machine.aftermath.readers import Opening, reads
from ritmelli.machine.build import build

UNDER_WAY = ("baixando", "instalando")
CHANGED = "the downloaded installer changed after it was checked"


def _digest(told: str, /) -> str:
    return hashlib.sha256(told.encode()).hexdigest()


def _reached(state: Any, before: str, version: str, /) -> bool:
    """Whether the app went from the version before to the target or past it, also by
    hand, or the task put another version in on the way."""
    known = [each for each in (updater.target(state), state.get("instalada")) if each]
    ahead = [each for each in known if updater.newer(each, before)]
    return any(not updater.newer(each, version) for each in ahead)


@reads("updater_failing")
def updater_failing(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark is a digest of the state, the version of the app, when the first
    failed round was, a digest of the last version whose setup did not start, and one of
    each failed setup already told. The days end with a round that went well or once the
    app reaches the version that the task was after. A round under way is neither, and
    one that offers again a version whose setup failed or did not start cures nothing.
    The task clears its counts when a setup of its own goes well and changes `instalada`
    then, so an equal count after that is another setup. A damaged state is for the
    reader `updater` to tell."""
    if (built := build()) is None:
        return bookmark
    match bookmark:
        case [last, str(app), int() | None as since, stuck, list(told)]:
            pass
        case _:
            last = since = stuck = None
            app, told = built.version, list[Json]()
    try:
        left = updater.read_state(opening)
        digest = hashlib.sha256(left).hexdigest()
        if digest == last and app == built.version:
            return bookmark
        state = json.loads(left)
    except (OSError, ValueError):
        return bookmark
    if _reached(state, app, built.version):
        since = None
    counts: dict[str, int] = state.get("falhas") or {}
    ahead = [each for each in counts if updater.newer(each, built.version)]
    setups: list[Json] = [
        _digest(f"{state.get('instalada')} {each} {counts[each]}") for each in ahead
    ]
    error = state.get("erro")
    if error == CHANGED or "_install" in updater.functions(state):
        stuck = _digest(updater.target(state))
    another = any(each not in told for each in setups)
    wrong = error is not None and not updater.about_installed(state, built.version)
    if digest != last and (another or wrong):
        ended = int(datetime.fromisoformat(state["quando"]).timestamp())
        since = ended if since is None else min(since, ended)
        days = timedelta(seconds=ended - since).days
        count = sum(counts[each] for each in ahead)
        diagnostics.reason("updater.failing", days=days, setups_failed=count)
    if error is None and state["estado"] not in UNDER_WAY:
        offer: dict[str, Any] = state.get("nova") or {"versao": ""}
        again = offer["versao"] in ahead or _digest(offer["versao"]) == stuck
        since = since if again else None
    return [digest, built.version, since, stuck, setups]
