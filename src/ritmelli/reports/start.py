"""The sender beside the app. In a run that may not send, or that cannot read the
certificates or a file of the build, nothing leaves, and a no still takes back the code
and what carries it. The app opens all the same. Where the build is known and the text
says that the reports go out, a listener makes the ones of the errors of the run, and
`attached` holds what makes the one a person asks for."""

from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import NamedTuple

from ritmelli import diagnostics
from ritmelli.diagnostics.journal import windows
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.build import Build, build
from ritmelli.reports import allowlist
from ritmelli.reports.compose import Context, Reports, WrittenBy
from ritmelli.reports.consent import sends
from ritmelli.reports.destination import DSN
from ritmelli.reports.installation import Installation
from ritmelli.reports.limits import Limits
from ritmelli.reports.listener import Listener
from ritmelli.reports.post import Server
from ritmelli.reports.report import Report
from ritmelli.reports.sender import NAME, Sender
from ritmelli.reports.spool import Spool

attached: list[tuple[Reports, Callable[[], Context]]] = []


class Beside(NamedTuple):
    sender: Sender
    listener: Listener | None


def ready(
    keeper: Keeper, installation: Installation, shown: str | None, folder: Path, /
) -> Beside | None:
    """Called before the sound, since it reads the certificates. While the usage text
    does not say that the reports go out, and from the source, no yes draws a code, and
    it gives None when there is no folder to take one back from. A folder it cannot look
    at may have one. A file of the build that cannot be read here is not told. The sound
    also has to come after the tables of a report. What the listener makes with no
    certificates waits for the next run."""
    server: Server | None = None
    built: Build | None = None
    attached.clear()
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

    spool = Spool(folder)
    sender = Sender(spool, server, installation, shown, may)
    if built is None:
        return Beside(sender, None)
    allowlist.make_tables()
    limits = Limits(folder / "limits.json")
    reports = Reports(spool, limits, built)
    now = WrittenBy(built.version, built.commit, windows() or "")
    wake, text = sender.wake, str(shown)
    listener = Listener(keeper, installation, text, now, reports, limits, wake)
    listener.read_before()
    attached.append((reports, listener.gather))
    return Beside(sender, listener)


def start(keeper: Keeper, beside: Beside | None, /) -> Callable[[], None]:
    """Gives what stops it, to call once the keeper stopped. Called before the page can
    send another choice, and while the journal is open: only then can one listen."""
    if beside is None:
        return lambda: None
    sender, listener = beside
    sender.start(keeper.snapshot().state[TelemetryState])
    keeper.subscribe(lambda now: sender.follow(now.state[TelemetryState]))
    if listener is None:
        return sender.stop
    diagnostics.on_open(listener.hear)

    def stop() -> None:
        sender.stop()
        listener.limits.close()

    return stop
