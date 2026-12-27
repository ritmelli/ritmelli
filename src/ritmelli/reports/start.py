"""The reports beside the app that runs. What takes too long beside the sound is made
before it starts, and the thread that sends follows the choice of the person."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from ritmelli import diagnostics
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.build import Build
from ritmelli.reports.allowlist import Kept
from ritmelli.reports.consent import sends
from ritmelli.reports.destination import DSN
from ritmelli.reports.installation import Installation
from ritmelli.reports.outline import registry_with_contract
from ritmelli.reports.post import Server
from ritmelli.reports.report import Report
from ritmelli.reports.sender import NAME, Sender
from ritmelli.reports.spool import Spool

type Start = Callable[[], Callable[[], None]]


@contextmanager
def _told() -> Generator[None]:
    """An error in here is a fault, and the app goes on."""
    try:
        yield
    except Exception as error:
        diagnostics.fault(error, NAME)


class Reporting:
    def __init__(
        self,
        keeper: Keeper,
        folder: Path,
        installation: Installation,
        shown: str,
        build: Build,
        /,
    ) -> None:
        self._keeper, self._installation, self._shown = keeper, installation, shown
        spool, server = Spool(folder), Server(DSN[build.channel])
        self._sender = Sender(spool, server, installation, shown, self._may_leave)

    def start(self) -> Callable[[], None]:
        """Reads the choice again once it follows it, for one made in between."""
        with _told():
            follow = self._sender.follow
            self._sender.start(self._telemetry())
            self._keeper.subscribe(lambda now: follow(now.state[TelemetryState]))
            follow(self._telemetry())
        return self._sender.stop

    def _telemetry(self) -> TelemetryState:
        return self._keeper.snapshot().state[TelemetryState]

    def _may_leave(self, report: Report, /) -> bool:
        return self._installation.may_leave(report, self._telemetry(), self._shown)


def ready(
    keeper: Keeper,
    folder: Path,
    installation: Installation,
    shown: str | None,
    build: Callable[[], Build | None],
    /,
) -> Start:
    """Gives what starts the reports, which gives what stops them. What would hold the
    sound up happens here, before it starts. With a usage text that does not say that
    the reports go out, or from the source, which has no channel, nothing starts and
    nothing goes to disk."""
    with _told():
        if sends(shown) and (made := build()):
            registry, _ = registry_with_contract()
            Kept.of_steps({"name": each} for each in registry.commands)
            return Reporting(keeper, folder, installation, shown, made).start
    return lambda: lambda: None
