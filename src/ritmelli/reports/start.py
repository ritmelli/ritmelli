"""The reports beside the app that runs."""

import math
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import override

from ritmelli import diagnostics
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine.build import Build
from ritmelli.reports.allowlist import Kept
from ritmelli.reports.consent import sends
from ritmelli.reports.destination import DSN
from ritmelli.reports.installation import Installation
from ritmelli.reports.outline import registry_with_contract
from ritmelli.reports.post import Answer, Server
from ritmelli.reports.report import Report
from ritmelli.reports.sender import NAME, Sender
from ritmelli.reports.spool import Spool

type StartReports = Callable[[], Callable[[], None]]


class Unreachable(Server):
    """Takes nothing in this run, so the reports wait on disk, and the thread that sends
    still does what the person chooses."""

    def __init__(self) -> None: ...

    @override
    def post(self, *_: object, **__: object) -> Answer:
        return Answer(None, math.inf)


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
        server: Server,
        /,
    ) -> None:
        self._keeper, self._installation, self._shown = keeper, installation, shown
        spool, may = Spool(folder), self._may_leave
        self._sender = Sender(spool, server, installation, shown, may)

    def start(self) -> Callable[[], None]:
        """Follows the choice first: when the thread does not start, what stops the
        reports still takes the code back after a no."""
        with _told():
            follow = self._sender.follow
            self._keeper.subscribe(lambda now: follow(now.state[TelemetryState]))
            self._sender.start(self._telemetry())
            return self._sender.stop
        return self._sender.take_back_if_due

    def _telemetry(self) -> TelemetryState:
        return self._keeper.snapshot().state[TelemetryState]

    def _may_leave(self, report: Report, /) -> bool:
        return self._installation.may_leave(report, self._telemetry(), self._shown)


def _server(build: Callable[[], Build | None], /) -> Server | None:
    """None from the source, which has no channel. Files of the build that cannot be
    read are no fault here: the app tells that one as it opens."""
    with _told():
        try:
            made = build()
        except (OSError, ValueError):
            return Unreachable()
        if made is None:
            return None
        registry, _ = registry_with_contract()
        Kept.of_steps({"name": each} for each in registry.commands)
        return Server(DSN[made.channel])
    return Unreachable()


def ready(
    keeper: Keeper,
    folder: Path,
    installation: Installation,
    shown: str | None,
    build: Callable[[], Build | None],
    /,
) -> StartReports:
    """Gives what starts the reports, which gives what stops them. What would hold the
    sound up happens here, before it starts. With a usage text that does not say that
    the reports go out, or from the source, nothing starts and nothing goes to disk."""
    if sends(shown) and (server := _server(build)):
        return Reporting(keeper, folder, installation, shown, server).start
    return lambda: lambda: None
