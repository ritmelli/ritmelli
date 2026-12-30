"""The sender beside the app. When the certificates or a file of the build cannot be
read, the app opens all the same: in that run nothing leaves, and a no still takes back
the code and what carries it."""

from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from ritmelli import diagnostics
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.build import build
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
    """Called before the sound, since it reads the certificates. None while the usage
    text the app shows does not say that the reports go out, and from the source. The
    journal already tells a file of the build that cannot be read."""
    if not sends(shown):
        return None
    server: Server | None = None
    with suppress(OSError, ValueError):
        built = build()
        if built is None:
            return None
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
    if sender is None:
        return lambda: None
    sender.start(keeper.snapshot().state[TelemetryState])
    keeper.subscribe(lambda now: sender.follow(now.state[TelemetryState]))
    return sender.stop
