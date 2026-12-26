"""The update task runs as SYSTEM and has no journal. When an exception stops a round,
its state keeps it as data until the next round. A setup that failed, or that changed
after its check, leaves only a text there, and nothing here tells it."""

import json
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


def _no_network(found: Any, /) -> bool:
    """Whether the network is what stopped the round. The download raises an error of
    its own from the one of the network. Any other error that has the network among its
    causes came later and took its place, such as a state that could not be written."""
    fault = found["fault"]
    types = [each["type"] for each in (fault, *fault["causes"])]
    stopped = types[: 2 if found["where"] == "download" else 1]
    return CERTIFICATE not in types and not NO_NETWORK.isdisjoint(stopped)


class Updater:
    """Tells the journal the exception that stopped a round, and an equal one only once
    while the app is open. A PC with no network is no reason for a report."""

    def __init__(self, folder: Path, /) -> None:
        self._folder = folder
        self._told: list[Any] = []

    def read(self) -> None:
        """The update task swaps the whole file at once, which Windows refuses while it
        is open here. So it is measured by what is read, and decoded once it closes."""
        try:
            with (self._folder / run_state.NAME).open("rb") as file:
                state = file.read(MOST_BYTES + 1)
        except FileNotFoundError:
            return
        if len(state) > MOST_BYTES:
            raise ValueError
        found = json.loads(state).get("fault")
        if found is None or found in self._told:
            return
        fault = {**found, "opens": False} if _no_network(found) else found
        if not diagnostics.passed("updater", fault):
            raise ValueError
        self._told.append(found)
