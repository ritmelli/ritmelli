"""The thread that sends the reports that wait in the spool, and that draws and forgets
the installation code as the person chooses. A failure never reaches the person: the
journal counts it, and a report the server may still take waits on disk."""

import math
from collections.abc import Callable, Iterator
from threading import Event, Thread
from time import monotonic, sleep, time
from typing import NamedTuple, override

from ritmelli import diagnostics
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json
from ritmelli.reports.consent import agreed
from ritmelli.reports.installation import Installation
from ritmelli.reports.post import Server, Withdrawn
from ritmelli.reports.report import Report
from ritmelli.reports.spool import PAUSE, Spool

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


class LastChoice(NamedTuple):
    """What the person chose last, and how many times in this run it was not a yes. Each
    of them still counts after the yes that follows it."""

    made: TelemetryState
    noes: int

    def then(self, made: TelemetryState, /) -> "LastChoice":
        return LastChoice(made, self.noes + (made.choice != "on"))


class Resting(list[Json]):
    """The sound runs before what reads it. A report the person asked for can hold
    hundreds of lines of stacks, which take too long to become objects in a row."""

    @override
    def __iter__(self) -> Iterator[Json]:
        sleep(PAUSE)
        return super().__iter__()


def _resting(given: Json, /) -> Json:
    if isinstance(given, dict):
        return {name: _resting(each) for name, each in given.items()}
    return Resting(map(_resting, given)) if isinstance(given, list) else given


class Sender:
    """Sends one report at a time, the oldest first. Before each one it asks may about
    all that wait, right before the post once more about that one, and again on the open
    connection. A report that may not leave goes from the disk. shown is the version of
    the usage text the app shows."""

    def __init__(
        self,
        spool: Spool,
        server: Server,
        installation: Installation,
        shown: str | None,
        may: Callable[[Report], bool],
        /,
    ) -> None:
        self._spool = spool
        self._server = server
        self._installation = installation
        self._shown = shown
        self._may = may
        self._choice = self._settled = LastChoice(TelemetryState(), 0)
        self._woken = Event()
        self._stopped = False
        self._failures = 0
        self._try_at = 0.0

    def start(self, telemetry: TelemetryState, /) -> None:
        """telemetry is the choice the app opens with. With no yes in it, the code that
        another run left goes first, with the reports that carry it."""
        self._settled = LastChoice(telemetry, 0)
        self._choice = self._choice.then(telemetry)
        Thread(target=self._run, name=NAME, daemon=True).start()

    def follow(self, telemetry: TelemetryState, /) -> None:
        """For each state of the app, on the kernel thread: it only keeps the choice and
        wakes the thread, which does the rest."""
        if telemetry != self._choice.made:
            self._choice = self._choice.then(telemetry)
            self._woken.set()

    def wake(self) -> None:
        """For a new report. A wait after a failure stays as long as it was."""
        self._woken.set()

    def stop(self) -> None:
        """Does not wait for the network: what did not leave stays on disk. The next run
        knows only the last choice, so one that the thread, held in a post, did not see
        takes the code back here. So does a code the disk refused to delete or to write.
        After a yes, the app then asks the person again."""
        self._stopped = True
        self._woken.set()
        if self._settled != self._choice or self._installation.id is None:
            self._take_back()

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
        the next turn. A choice made since the turn began starts another one. The sound
        runs between the read of the queue and the envelope."""
        choice = self._choice
        self._settle(choice)
        report = self._oldest()
        if report is None:
            return math.inf
        wait = self._try_at - monotonic()
        if wait > 0:
            return wait
        sleep(PAUSE)
        self._send(report)
        return 0.0

    def _settle(self, choice: LastChoice, /) -> None:
        """A yes of this run to the usage text the app shows draws another code, also
        with no no before it: what happened while that text had no answer comes before
        the code."""
        if choice.noes > self._settled.noes:
            self._take_back()
        due = self._installation.id is None or choice.made != self._settled.made
        if due and agreed(choice.made, self._shown):
            self._installation.draw()
        self._settled = choice

    def _take_back(self) -> None:
        """The code goes first: with it gone, no report that carries it may leave."""
        self._installation.forget()
        self._spool.clear()

    def _oldest(self) -> Report | None:
        oldest: Report | None = None
        for data in self._spool.waiting():
            report = Report.read({n: _resting(each) for n, each in data.items()})
            if report is not None and self._may(report):
                oldest = oldest or report
            else:
                self._spool.drop(str(data["id"]))
        return oldest

    def _send(self, report: Report, /) -> None:
        """A choice made since the turn began holds the report back, also on the open
        connection, and the next turn says whether it leaves."""
        now = time()
        envelope = report.envelope(now)

        def may() -> bool:
            return self._may(report) and self._choice == self._settled

        try:
            if not may():
                raise Withdrawn
            status, asked = self._server.post(envelope, may)
        except Withdrawn:
            if self._choice == self._settled:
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
