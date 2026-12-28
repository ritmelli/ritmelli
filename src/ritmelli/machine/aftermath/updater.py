"""The update task runs as SYSTEM and has no journal. When an exception stops a round,
its state keeps it as data until the next round. A setup that failed, or that changed
after its check, leaves only a text there, and nothing here tells it."""

import contextlib
import hashlib
import json
import re
from itertools import pairwise
from typing import Any

from ritmelli import diagnostics
from ritmelli.diagnostics.outside import KINDS
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Opening, reads
from ritmelli.machine.installed import UPDATE_FOLDER
from ritmelli.update import run_state

type Number = tuple[int, ...]

MOST_BYTES = 256 << 10
STATE_WRITER = "update/run_state.py"
CERTIFICATE = "SSLCertVerificationError"
NO_NETWORK = frozenset(
    "URLError TimeoutError ConnectionResetError ConnectionAbortedError"
    " RemoteDisconnected".split()
)


def _number(version: str, /) -> Number:
    """The format of parse_version, without loading the signature library in the app."""
    match = re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,6})", version)
    return tuple(map(int, match.groups())) if match else ()


def _installed(opening: Opening) -> Number:
    version = opening.app / "_internal/version.txt"
    with contextlib.suppress(OSError, UnicodeError):
        return _number(version.read_bytes().decode("ascii"))
    return ()


def _no_network(found: Any, /) -> bool:
    """Whether the network is what stopped the round. The download raises an error of
    its own from the one of the network. Any other error that has the network among its
    causes came later and took its place, such as a state that could not be written."""
    fault = found["fault"]
    types = [each["type"] for each in (fault, *fault["causes"])]
    stopped = types[: 2 if found["where"] == "download" else 1]
    return CERTIFICATE not in types and not NO_NETWORK.isdisjoint(stopped)


def _on_offer(found: Any, /) -> bool:
    """A retry writes to the log directly. When the download itself gives up,
    it raises a plain OSError with any error numbers coming from its cause."""
    fault = found["fault"]
    errors = (fault, *fault["causes"])
    frames = [f for error in errors for f in error["frames"]]
    if any(f["file"] == STATE_WRITER or f["function"] == "_log" for f in frames):
        return False
    if found["where"] == "download":
        ours = [f["function"] for f in frames if f["ours"]]
        if fault["causes"] or ours[-1:] != ["download"]:
            return True
        return (
            frames[-1]["function"] == "download"
            and fault["type"] == "OSError"
            and not fault["numbers"]
        )
    return any(
        step["function"] == "_install" and call["function"] == "spawn_detached"
        for error in errors
        for step, call in pairwise(error["frames"])
    )


def read_state(opening: Opening, /) -> bytes:
    """Windows refuses the swap of a file open here, so it is measured by what is read,
    and decoded once it closes."""
    with (opening.app / UPDATE_FOLDER / run_state.NAME).open("rb") as file:
        state = file.read(MOST_BYTES + 1)
    if len(state) > MOST_BYTES:
        raise ValueError
    return state


@reads("updater")
def updater(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark is a digest of the whole state, which holds the time of its last
    change: the same state tells nothing again, and an equal exception in a later round
    does. A PC with no network is no reason for a report."""
    try:
        state = read_state(opening)
    except FileNotFoundError:
        return bookmark
    digest = hashlib.sha256(state).hexdigest()
    if digest == bookmark:
        return bookmark
    saved = json.loads(state)
    found = saved.get("fault")
    if found is not None:
        match saved.get("nova"):
            case {"versao": str(version)}:
                offered = _number(version)
            case _:
                offered = ()
        if () < offered <= _installed(opening) and _on_offer(found):
            KINDS[found["kind"]](found)
            return digest
        fault = {**found, "opens": False} if _no_network(found) else found
        if not diagnostics.passed("updater", fault):
            raise ValueError
    return digest
