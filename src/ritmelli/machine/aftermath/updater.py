"""The update task runs as SYSTEM and has no journal. When an exception stops a round,
its state keeps it as data until the next round. A setup that failed, or that changed
after its check, leaves only a text there, and nothing here tells it. `setup_log` reads
the log of the one that failed."""

import json
from typing import Any

from ritmelli import diagnostics
from ritmelli.kernel.codec import Json
from ritmelli.machine.aftermath.readers import Opening, changed, reads
from ritmelli.machine.installed import UPDATE_FOLDER
from ritmelli.update import run_state

CERTIFICATE = "SSLCertVerificationError"
NO_NETWORK = frozenset(
    "URLError TimeoutError ConnectionResetError ConnectionAbortedError"
    " RemoteDisconnected".split()
)


def _no_network(fault: Any, /) -> bool:
    types = {each["type"] for each in (fault, *fault["causes"])}
    return CERTIFICATE not in types and not types.isdisjoint(NO_NETWORK)


@reads("updater")
def updater(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark is a digest of the whole state, which holds the time of its last
    change: the same state tells nothing again, and an equal exception in a later round
    does. A PC with no network is no reason for a report."""
    new = changed(opening.app / UPDATE_FOLDER / run_state.NAME, bookmark)
    if new is None:
        return bookmark
    digest, told = new
    found = json.loads(told).get("fault")
    if found is not None:
        quiet = _no_network(found["fault"])
        fault = {**found, "opens": False} if quiet else found
        if not diagnostics.passed("updater", fault):
            raise ValueError
    return digest
