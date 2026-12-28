"""The reports beside the app that runs."""

import math
from collections.abc import Callable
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


def _server(build: Callable[[], Build | None], /) -> Server | None:
    """None from the source, which has no channel. Files of the build that cannot be
    read are no fault here: the app tells that one as it opens."""
    try:
        try:
            made = build()
        except (OSError, ValueError):
            return Unreachable()
        if made is None:
            return None
        registry, _ = registry_with_contract()
        Kept.of_steps({"name": each} for each in registry.commands)
        return Server(DSN[made.channel])
    except Exception as error:
        diagnostics.fault(error, NAME)
        return Unreachable()


def ready(
    keeper: Keeper,
    folder: Path,
    installation: Installation,
    shown: str | None,
    build: Callable[[], Build | None],
    /,
) -> StartReports:
    """Prepare the tables and certificates before sound starts. Without a channel
    or a usage text that covers sending, no sender starts and nothing goes to disk."""
    if not sends(shown) or (server := _server(build)) is None:
        return lambda: lambda: None

    def telemetry() -> TelemetryState:
        return keeper.snapshot().state[TelemetryState]

    def may_leave(report: Report) -> bool:
        current = telemetry()
        return installation.may_leave(report, current, shown)

    sender = Sender(Spool(folder), server, installation, shown, may_leave)

    def start() -> Callable[[], None]:
        try:
            keeper.subscribe(lambda now: sender.follow(now.state[TelemetryState]))
            sender.start(telemetry())
        except Exception as error:
            diagnostics.fault(error, NAME)
            return sender.take_back_if_due
        return sender.stop

    return start
