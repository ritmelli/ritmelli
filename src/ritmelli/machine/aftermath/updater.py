"""The update task runs as SYSTEM and has no journal. Its state keeps how its last round
ended until the next one: an exception as data, and a setup that failed, or that changed
after its check, only as a text or a count."""

import contextlib
import hashlib
import json
import os
import re
from typing import Any, BinaryIO

from ritmelli import diagnostics
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Opening, reads
from ritmelli.machine.build import build
from ritmelli.machine.installed import UPDATE_FOLDER
from ritmelli.update import run_state

type Number = tuple[int, ...]

MOST_BYTES = 256 << 10
DAY_S = 24 * 60 * 60
UNDER_WAY = ("baixando", "instalando")
STATE_WRITER = "update/run_state.py"
CERTIFICATE = "SSLCertVerificationError"
NO_NETWORK = frozenset(
    "URLError TimeoutError ConnectionResetError ConnectionAbortedError"
    " RemoteDisconnected".split()
)


def _number(version: object, /) -> Number:
    """() for none. The parse_version of the update task would bring the library that
    checks signatures into the app that plays."""
    return tuple(int(each) for each in re.findall(r"\d+", str(version)))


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
    the check, or of the rest of a round, is about no version. Nor is one of a write of
    the state, which can still have the offer of an older round."""
    frames = fault["fault"]["frames"]
    if any(each["file"] == STATE_WRITER for each in frames):
        return False
    steps = {each["function"] for each in frames}
    return fault["where"] == "download" or "_install" in steps


def _broke(state: dict[str, Any], *, reached: bool) -> bool:
    """Whether an error stopped the round. One about a version that this app already
    reached is past, such as a setup that the person then ran by hand."""
    fault = state.get("fault")
    if fault is not None and not _on_offer(fault):
        return True
    return bool(state.get("erro")) and not reached


def _told(kept: dict[str, Any], /) -> dict[Number, int]:
    """How many failed setups of each version were told. None in a damaged bookmark."""
    setups: Any = kept.get("setups")
    with contextlib.suppress(TypeError, ValueError):
        return {tuple(v): n for *v, n in setups if isinstance(n, int)}
    return {}


def _capped(file: BinaryIO, /) -> bytes:
    """Windows refuses the swap of a file open here, so it is measured by what is read,
    and decoded once it closes."""
    state = file.read(MOST_BYTES + 1)
    if len(state) > MOST_BYTES:
        raise ValueError
    return state


def read_state(opening: Opening, /) -> bytes:
    with (opening.app / UPDATE_FOLDER / run_state.NAME).open("rb") as file:
        return _capped(file)


@reads("updater")
def updater(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark has a digest of the whole state, which holds the time of its last
    change: the same state tells nothing again, and an equal exception in a later round
    does. It also has the time of the first round that failed, of those the app read
    since one went well, and the failed setups told of each version, as long as the task
    counts them. A round failed with an error, or when the task counts one more failed
    setup of a version ahead of this app, whatever it offers now. The time stays in a
    round under way, which has no error and brings a version ahead of this app, and in
    one that offers again a setup already told, and its date is the one of the file that
    was read. A PC with no network is no reason for a report."""
    try:
        with (opening.app / UPDATE_FOLDER / run_state.NAME).open("rb") as file:
            now = int(os.fstat(file.fileno()).st_mtime)
            data = _capped(file)
    except FileNotFoundError:
        return bookmark
    digest = hashlib.sha256(data).hexdigest()
    kept = bookmark if isinstance(bookmark, dict) else {}
    if kept.get("seen") == digest:
        return bookmark
    state: dict[str, Any] = json.loads(data)
    mine = _number(built.version) if (built := build()) else ()
    offered = _number((state.get("nova") or dict[str, Any]()).get("versao"))
    failures: dict[str, int] = state.get("falhas") or {}
    counts = {_number(v): n for v, n in failures.items()}
    before = _told(kept)
    told = {v: min(n, before.get(v, 0)) for v, n in counts.items()}
    ahead = {v: n for v, n in counts.items() if v > mine}
    reached = () < offered <= mine
    ended = state.get("erro") or reached
    under_way = not ended and state.get("estado") in UNDER_WAY
    broke = _broke(state, reached=reached)
    more = any(n > told[v] for v, n in ahead.items())
    tells = not under_way and (broke or more)
    if tells:
        told |= ahead
    setups: Json = [[*v, n] for v, n in told.items()]
    if not tells:
        same = kept if under_way or offered in ahead else {}
        return {**same, "seen": digest, "setups": setups}
    first = kept.get("since")
    since = min(first, now) if type(first) is int else now
    if broke and (fault := state.get("fault")) is not None:
        quiet = {"opens": False} if _no_network(fault) else {}
        if not diagnostics.passed("updater", {**fault, **quiet}):
            raise ValueError
    days, setups_failed = (now - since) // DAY_S, sum(ahead.values())
    diagnostics.reason("updater.failing", days=days, setups_failed=setups_failed)
    return {"seen": digest, "since": since, "setups": setups}
