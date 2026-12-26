"""The update task runs as SYSTEM and has no journal. When an exception stops a round,
its state keeps it as data until the next round. A setup that failed, or that changed
after its check, leaves only a text there, and nothing here tells it."""

from pathlib import Path
from typing import Any

from ritmelli import diagnostics
from ritmelli.update import run_state

MOST_BYTES = 256 << 10
CERTIFICATE = "SSLCertVerificationError"
NO_NETWORK = frozenset(
    "URLError TimeoutError ConnectionResetError ConnectionAbortedError"
    " RemoteDisconnected".split()
)


def _no_network(fault: Any, /) -> bool:
    types = {each["type"] for each in (fault, *fault["causes"])}
    return CERTIFICATE not in types and not types.isdisjoint(NO_NETWORK)


class Updater:
    """Tells the journal the exception that stopped a round, and an equal one only once
    while the app is open. A PC with no network is no reason for a report."""

    def __init__(self, folder: Path, /) -> None:
        self._folder = folder
        self._told: list[Any] = []

    def read(self) -> None:
        file = self._folder / run_state.NAME
        if not file.exists():
            return
        state: dict[str, Any] = {}
        if file.stat().st_size <= MOST_BYTES:
            state = run_state.read(self._folder)
        if not state:
            raise ValueError
        found = state.get("fault")
        if found is None or found in self._told:
            return
        quiet = _no_network(found["fault"])
        fault = {**found, "opens": False} if quiet else found
        if not diagnostics.passed("updater", fault):
            raise ValueError
        self._told.append(found)
