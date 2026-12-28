"""The update task runs as SYSTEM and has no journal. When an exception stops a round,
its state keeps it as data until the next round. A setup that failed, or that changed
after its check, leaves a message, a count or both."""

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
    """Unlike parse_version, this loads no signature library in the app."""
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
    """A failed state write can leave an older offer, even during a download."""
    frames = fault["fault"]["frames"]
    if any(each["file"] == STATE_WRITER for each in frames):
        return False
    return fault["where"] == "download" or any(
        each["function"] == "_install" for each in frames
    )


def _failures(state: dict[str, Any], mine: Number) -> tuple[Number, dict[Number, int]]:
    """After withdrawal, the offer is past if the app has reached every candidate."""
    raw = (state.get("falhas") or dict[str, int]()).items()
    counts = {_number(v): n for v, n in raw if type(n) is int}
    if new := state.get("nova"):
        return _number(new.get("versao")), counts
    if state.get("erro") and not state.get("fault"):
        exhausted = [v for v, n in counts.items() if n >= run_state.SETUP_TRIES]
        if len(exhausted) == 1:
            return exhausted[0], counts
        if exhausted and (latest := max(exhausted)) <= mine:
            return latest, counts
    return (), counts


def _counts(setups: Any, /) -> dict[Number, int]:
    """The counts per version from the bookmark, or none if damaged."""
    with contextlib.suppress(TypeError, ValueError):
        return {tuple(v): n for *v, n in setups if isinstance(n, int)}
    return {}


def _rows(counts: dict[Number, int]) -> Json:
    return [[*v, n] for v, n in counts.items()]


def read_state(opening: Opening, /) -> bytes:
    """Windows refuses the swap of a file open here, so it is measured by what is read,
    and decoded once it closes."""
    with (opening.app / UPDATE_FOLDER / run_state.NAME).open("rb") as file:
        return _capped(file)


def _capped(file: BinaryIO, /) -> bytes:
    state = file.read(MOST_BYTES + 1)
    if len(state) > MOST_BYTES:
        raise ValueError
    return state


def _remaining(bookmark: Json, mine: Number, /) -> dict[str, Json]:
    match bookmark:
        case {"offer": [int(a), int(b), int(c)], **rest} if (a, b, c) <= mine:
            rest.pop("since", None)
            return rest
        case _:
            return bookmark if isinstance(bookmark, dict) else {}


@reads("updater")
def updater(opening: Opening, bookmark: Json, /) -> Json:
    """Tell each state once. A round under way can raise a count before we tell it.
    A drop in any count since the last read means an installation succeeded."""
    try:
        with (opening.app / UPDATE_FOLDER / run_state.NAME).open("rb") as file:
            now = int(os.fstat(file.fileno()).st_mtime)
            data = _capped(file)
    except FileNotFoundError:
        return bookmark
    digest = hashlib.sha256(data).hexdigest()
    mine = _number(built.version) if (built := build()) else ()
    kept = _remaining(bookmark, mine)
    same = kept.get("seen") == digest
    if same and kept is bookmark:
        return kept
    told = _counts(kept.get("setups"))
    observed = _counts(kept.get("observed")) or told
    state: dict[str, Any] = {} if same else json.loads(data)
    offered, counts = ((), observed) if same else _failures(state, mine)
    if not same and any(counts.get(v, 0) < n for v, n in observed.items()):
        kept, told = {}, {}
    ahead = {v: n for v, n in counts.items() if v > mine}
    reached, found = () < offered <= mine, state.get("fault")
    under_way = not (state.get("erro") or reached) and state.get("estado") in UNDER_WAY
    broke = (found is not None and not _on_offer(found)) or (
        bool(state.get("erro")) and not reached
    )
    more = [v for v, n in ahead.items() if n > told.get(v, 0)]
    tells = not under_way and (broke or more)
    if tells:
        told |= ahead
    mark: Json = {"seen": digest, "setups": _rows(told), "observed": _rows(counts)}
    first = kept.get("since")
    if not tells and not (under_way or offered in ahead):
        return mark
    if target := offered if offered > mine else max(more, default=()):
        mark["offer"] = list(target)
    if not tells:
        return {**kept, **mark}
    since = min(first, now) if type(first) is int else now
    if broke and found is not None:
        fault = {**found, "opens": False} if _no_network(found) else found
        if not diagnostics.passed("updater", fault):
            raise ValueError
    days, setups_failed = (now - since) // DAY_S, sum(ahead.values())
    diagnostics.reason("updater.failing", days=days, setups_failed=setups_failed)
    return {**kept, **mark, "since": since}
