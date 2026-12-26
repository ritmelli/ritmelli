"""The thread that sends the reports that wait in the spool. A failure never reaches the
person: the journal counts it, and a report the server may still take waits on disk."""

import math
from collections.abc import Callable
from functools import partial
from threading import Event, Thread
from time import monotonic, time

from ritmelli import diagnostics
from ritmelli.kernel import Constant
from ritmelli.reports.post import Server, Withdrawn
from ritmelli.reports.report import Report
from ritmelli.reports.spool import Spool

NAME = "ritmelli-reports"
RETRIES = tuple(
    Constant(
        minutes * 60,
        "s",
        why="A short failure costs a minute, and a day with no network about 15 tries.",
    )
    for minutes in (1, 5, 30, 120)
)
LONGEST_ASKED = Constant(
    24 * 60 * 60, "s", why="A wrong answer of the server costs one day at most."
)


class Sender:
    """Sends one report at a time, the oldest first. Before each one it asks may about
    all that wait, right before the post once more about that one, and again on the open
    connection. A report that may not leave goes from the disk."""

    def __init__(
        self, spool: Spool, server: Server, may: Callable[[Report], bool], /
    ) -> None:
        self._spool = spool
        self._server = server
        self._may = may
        self._woken = Event()
        self._stopped = False
        self._failures = 0
        self._try_at = 0.0

    def start(self) -> None:
        Thread(target=self._run, name=NAME, daemon=True).start()

    def wake(self) -> None:
        """For a new report or another choice of the person. A wait after a failure
        stays as long as it was."""
        self._woken.set()

    def stop(self) -> None:
        """Does not wait for the network: what did not leave stays on disk."""
        self._stopped = True
        self._woken.set()

    def _run(self) -> None:
        """Never sleeps past the last of RETRIES: a report whose file the disk refused
        to read still waits, and the spool does not tell it from none."""
        while not self._stopped:
            try:
                wait = self._turn()
            except Exception as error:
                diagnostics.fault(error, NAME)
                wait = self._after_a_failure()
                self._try_at = max(self._try_at, monotonic() + wait)
            self._woken.wait(min(wait, RETRIES[-1]))
            self._woken.clear()

    def _turn(self) -> float:
        """Sends one report, if there is one and its time came, and gives the seconds to
        the next turn."""
        report = self._oldest()
        if report is None:
            return math.inf
        wait = self._try_at - monotonic()
        if wait > 0:
            return wait
        self._send(report)
        return 0.0

    def _oldest(self) -> Report | None:
        leaving: list[Report] = []
        for data in self._spool.waiting():
            report = Report.read(data)
            if report is not None and self._may(report):
                leaving.append(report)
            else:
                self._spool.drop(str(data["id"]))
        return leaving[0] if leaving else None

    def _send(self, report: Report, /) -> None:
        now = time()
        envelope = report.envelope(now)
        may = partial(self._may, report)
        try:
            if not may():
                raise Withdrawn
            status, asked = self._server.post(envelope, may)
        except Withdrawn:
            self._spool.drop(report.id)
            return
        wait = min(asked, LONGEST_ASKED)
        if status is not None and status // 100 == 2:
            self._spool.sent(report.id, now)
            self._failures = 0
        else:
            http = {} if status is None else {"http": status}
            diagnostics.reason("reports.refused", **http)
            if status in (400, 413):
                self._spool.drop(report.id)
            elif status in (401, 403):
                wait = math.inf
            elif status != 429 or not asked:
                wait = max(wait, self._after_a_failure())
        self._try_at = monotonic() + wait

    def _after_a_failure(self) -> float:
        wait = RETRIES[min(self._failures, len(RETRIES) - 1)]
        self._failures += 1
        return wait
