"""The update task runs as SYSTEM and has no journal. When an exception stops a round,
its state keeps it as data until the next round. A setup that failed, or that changed
after its check, leaves only a text there, and nothing here tells it."""

import hashlib
import json
from typing import Any

from ritmelli import diagnostics
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Opening, reads
from ritmelli.machine.installed import UPDATE_FOLDER
from ritmelli.update import run_state

MOST_BYTES = 256 << 10
CERTIFICATE = "SSLCertVerificationError"
NO_NETWORK = frozenset(
    "URLError TimeoutError ConnectionResetError ConnectionAbortedError"
    " RemoteDisconnected".split()
)


def _no_network(found: Any, /) -> bool:
    """Whether the network is what stopped the round. The download raises an error of
    its own from the one of the network. Any other error that has the network among its
    causes came later and took its place, such as a state that could not be written."""
    fault = found["fault"]
    types = [each["type"] for each in (fault, *fault["causes"])]
    stopped = types[: 2 if found["where"] == "download" else 1]
    return CERTIFICATE not in types and not NO_NETWORK.isdisjoint(stopped)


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
    found = json.loads(state).get("fault")
    if found is not None:
        fault = {**found, "opens": False} if _no_network(found) else found
        if not diagnostics.passed("updater", fault):
            raise ValueError
    return digest
