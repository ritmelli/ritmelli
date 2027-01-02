"""The sender beside the app. In a run that may not send, or that cannot read the
certificates or a file of the build, nothing leaves, and a no still takes back the code
and what carries it. The app opens all the same."""

from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from ritmelli import diagnostics
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.build import build
from ritmelli.ports.reports import run
from ritmelli.reports.consent import sends
from ritmelli.reports.destination import DSN
from ritmelli.reports.installation import Installation
from ritmelli.reports.post import Server
from ritmelli.reports.report import Report
from ritmelli.reports.sender import NAME, Sender
from ritmelli.reports.spool import Spool


def ready(
    keeper: Keeper, installation: Installation, shown: str | None, folder: Path, /
) -> Sender | None:
    """Called before the sound, since it reads the certificates. While the usage text
    does not say that the reports go out, and from the source, no yes draws a code, and
    it gives None when there is no folder to take one back from. A folder it cannot look
    at may have one. The journal already tells a file of the build that cannot be
    read."""
    server: Server | None = None
    with suppress(OSError, ValueError):
        built = build() if sends(shown) else None
        if built is None:
            shown = None
            try:
                folder.stat()
            except FileNotFoundError:
                return None
        else:
            try:
                server = Server(DSN[built.channel])
            except Exception as error:
                diagnostics.fault(error, NAME)

    def may(report: Report) -> bool:
        telemetry = keeper.snapshot().state[TelemetryState]
        return installation.may_leave(report, telemetry, shown)

    return Sender(Spool(folder), server, installation, shown, may)


def start(keeper: Keeper, sender: Sender | None, /) -> Callable[[], None]:
    """Gives what stops it, to call once the keeper stopped. Called before the page can
    send another choice."""
    run.taking_back[:] = [] if sender is None else [sender.take_back_code]
    if sender is None:
        return lambda: None
    sender.start(keeper.snapshot().state[TelemetryState])
    keeper.subscribe(lambda now: sender.follow(now.state[TelemetryState]))
    return sender.stop
