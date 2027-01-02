"""The update task runs as SYSTEM and has no journal. When an exception stops a round,
its state keeps it as data until the next round. A setup that failed, or that changed
after its check, leaves only a text there, and the reader `updater_failing` tells it."""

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


def newer(version: str, than: str, /) -> bool:
    """`parse_version` of the update task comes with the library of the signatures,
    which the open app does not load."""
    first, second = (re.findall(r"\d+", each) for each in (version, than))
    return [*map(int, first)] > [*map(int, second)]


def wanted(state: Any, /) -> Any:
    """The new version of the state, or with none the one of the last setup started."""
    new = state.get("nova")
    return new["versao"] if new else state.get("versao")


def functions(state: Any, /) -> list[str]:
    """The ones that the error went through, or none when it is only a text."""
    fault = state.get("fault")
    return [each["function"] for each in fault["fault"]["frames"]] if fault else []


def about_installed(state: Any, version: str, /) -> bool:
    """Whether the version that the error is about is already in the app, as after the
    person ran by hand a setup that Windows refused to start. A download and the start
    of a setup are about the wanted version, and so is an error with only a text. Any
    other error, such as one of the check or of the write that puts a new version in the
    state, is about no version."""
    path, about = functions(state), wanted(state)
    downloads = "_download" in path and "write" not in path
    if path and not (downloads or "_install" in path):
        return False
    return about is not None and not newer(about, version)


@reads("updater")
def updater(opening: Opening, bookmark: Json, /) -> Json:
    """The bookmark is a digest of the whole state, which holds the time of its last
    change: the same state tells nothing again, and an equal exception in a later round
    does. One about a version already installed is past, and is not told. A PC with no
    network is no reason for a report."""
    try:
        state = read_state(opening)
    except FileNotFoundError:
        return bookmark
    digest = hashlib.sha256(state).hexdigest()
    if digest == bookmark:
        return bookmark
    left, built = json.loads(state), build()
    found = left.get("fault")
    if found is not None and not (built and about_installed(left, built.version)):
        fault = {**found, "opens": False} if _no_network(found) else found
        if not diagnostics.passed("updater", fault):
            raise ValueError
    return digest
