"""The update task runs as SYSTEM and has no journal. Its state keeps how its last round
ended until the next one: an exception as data, and a setup that failed, or that changed
after its check, only as a text or a count."""

import hashlib
import json
import re
from typing import Any

from ritmelli import diagnostics
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Opening, reads
from ritmelli.machine.build import build
from ritmelli.machine.installed import UPDATE_FOLDER
from ritmelli.update import run_state

MOST_BYTES = 256 << 10
DAY_S = 24 * 60 * 60
UNDER_WAY = ("baixando", "instalando")
CERTIFICATE = "SSLCertVerificationError"
NO_NETWORK = frozenset(
    "URLError TimeoutError ConnectionResetError ConnectionAbortedError"
    " RemoteDisconnected".split()
)


def _number(version: object, /) -> list[int]:
    """[] for none. The parse_version of the update task would bring the library that
    checks signatures into the app that plays."""
    return [int(each) for each in re.findall(r"\d+", str(version))]


def _no_network(found: Any, /) -> bool:
    """Whether the network is what stopped the round. The download raises an error of
    its own from the one of the network. Any other error that has the network among its
    causes came later and took its place, such as a state that could not be written."""
    fault = found["fault"]
    types = [each["type"] for each in (fault, *fault["causes"])]
    stopped = types[: 2 if found["where"] == "download" else 1]
    return CERTIFICATE not in types and not NO_NETWORK.isdisjoint(stopped)


def _on_offer(fault: Any, /) -> bool:
    """Whether it broke in the download or the start of the setup on offer. An error of
    the check, or of the rest of a round, is about no version."""
    steps = {each["function"] for each in fault["fault"]["frames"]}
    return fault["where"] == "download" or "_install" in steps


def _fails(state: dict[str, Any], failures: dict[Any, int], mine: list[int], /) -> bool:
    """What failed about a version this app already reached is past, such as a setup
    that the person then ran by hand. The round that finds a failed setup offers it
    again, and that write leaves only the count of it."""
    fault, nova = state.get("fault"), state.get("nova") or dict[str, Any]()
    if fault is not None and not _on_offer(fault):
        return True
    offered = nova.get("versao")
    number = _number(offered)
    failed = state.get("erro") or failures.get(offered)
    return bool(failed) and (not number or number > mine)


@reads("updater")
def updater(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark has a digest of the whole state, which holds the time of its last
    change: the same state tells nothing again, and an equal exception in a later round
    does. It also has the time of the first round that failed, of those the app read
    since one went well, and the failed setups told last. A round under way, which has
    no error, is neither, nor is one that offers again a setup already told, so both
    stay. A PC with no network is no reason for a report. Windows refuses the swap of a
    file open here, so it is measured by what is read, and decoded once it closes."""
    path = opening.app / UPDATE_FOLDER / run_state.NAME
    try:
        found = path.stat()
        with path.open("rb") as file:
            told = file.read(MOST_BYTES + 1)
    except FileNotFoundError:
        return bookmark
    if len(told) > MOST_BYTES:
        raise ValueError
    digest = hashlib.sha256(told).hexdigest()
    kept = bookmark if isinstance(bookmark, dict) else {}
    if kept.get("seen") == digest:
        return bookmark
    state: dict[str, Any] = json.loads(told)
    mine = _number(built.version) if (built := build()) else []
    failures: dict[Any, int] = state.get("falhas") or {}
    ahead = {v: n for v, n in failures.items() if _number(v) > mine}
    setups: Json = [[*_number(v), n] for v, n in ahead.items()]
    fails = _fails(state, failures, mine)
    again = fails and setups == kept.get("setups")
    if not state.get("erro") and (again or state.get("estado") in UNDER_WAY):
        return {**kept, "seen": digest}
    if not fails:
        return {"seen": digest}
    first, now = kept.get("since"), int(found.st_mtime)
    since = min(first, now) if isinstance(first, int) else now
    if (fault := state.get("fault")) is not None:
        quiet = {"opens": False} if _no_network(fault) else {}
        if not diagnostics.passed("updater", {**fault, **quiet}):
            raise ValueError
    days, setups_failed = (now - since) // DAY_S, sum(ahead.values())
    diagnostics.reason("updater.failing", days=days, setups_failed=setups_failed)
    return {"seen": digest, "since": since, "setups": setups}
