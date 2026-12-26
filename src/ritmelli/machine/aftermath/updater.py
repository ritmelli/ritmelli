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


def _no_network(fault: Any, /) -> bool:
    types = {each["type"] for each in (fault, *fault["causes"])}
    return CERTIFICATE not in types and not types.isdisjoint(NO_NETWORK)


def _fails(state: dict[str, Any], failures: dict[Any, int], mine: list[int], /) -> bool:
    """What failed about a version this app already reached is past, such as a setup
    that the person then ran by hand. The round that finds a failed setup downloads it
    again, and then only the count is left of it."""
    fault, nova = state.get("fault"), state.get("nova") or dict[str, Any]()
    if fault and fault["where"] != "download":
        return True
    offered = nova.get("versao")
    number = _number(offered)
    failed = fault or state.get("erro") or failures.get(offered)
    return bool(failed) and (not number or number > mine)


@reads("updater")
def updater(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark has a digest of the whole state, which holds the time of its last
    change: the same state tells nothing again, and an equal exception in a later round
    does. It also has the time of the first round that failed, of those the app read
    since one went well. A round under way is neither, so that time stays. A PC with no
    network is no reason for a report."""
    file = opening.app / UPDATE_FOLDER / run_state.NAME
    if not file.exists():
        return bookmark
    found = file.stat()
    if found.st_size > MOST_BYTES:
        raise ValueError
    told = file.read_bytes()
    digest = hashlib.sha256(told).hexdigest()
    kept = bookmark if isinstance(bookmark, dict) else {}
    if kept.get("seen") == digest:
        return bookmark
    state: dict[str, Any] = json.loads(told)
    mine = _number(built.version) if (built := build()) else []
    if state.get("estado") in UNDER_WAY:
        return {**kept, "seen": digest}
    failures: dict[Any, int] = state.get("falhas") or {}
    if not _fails(state, failures, mine):
        return {"seen": digest}
    ahead = sum(n for version, n in failures.items() if _number(version) > mine)
    first, now = kept.get("since"), int(found.st_mtime)
    since = min(first, now) if isinstance(first, int) else now
    if fault := state.get("fault"):
        quiet = {"opens": False} if _no_network(fault["fault"]) else {}
        if not diagnostics.passed("updater", {**fault, **quiet}):
            raise ValueError
    days = (now - since) // DAY_S
    diagnostics.reason("updater.failing", days=days, setups_failed=ahead)
    return {"seen": digest, "since": since}
