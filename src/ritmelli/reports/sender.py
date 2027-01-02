"""The thread that sends the reports that wait in the spool. A failure never reaches the
person: the journal counts it, and a report the server may still take waits on disk."""

import math
from collections.abc import Callable, Iterator
from contextlib import suppress
from threading import Event, Lock, Thread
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
from ritmelli.storage import disk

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
    made: TelemetryState
    ended: int = 0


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
    connection. A report that may not leave goes from the disk. With no server it only
    follows the choice, and the rest stays. With no shown text either, a yes draws no
    code, and only a no takes one back."""

    def __init__(
        self,
        spool: Spool,
        server: Server | None,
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
        self._choice = self._settled = self._drawn_for = LastChoice(TelemetryState())
        self._drawing = Lock()
        self._woken = Event()
        self._stopped = False
        self._failures = 0
        self._try_at = 0.0

    def start(self, telemetry: TelemetryState, /) -> None:
        choice = telemetry.choice
        ended = choice == "off" if self._shown is None else choice != "on"
        self._choice = LastChoice(telemetry, int(ended))
        self._settled = self._drawn_for = LastChoice(telemetry)
        Thread(target=self._run, name=NAME, daemon=True).start()

    def follow(self, telemetry: TelemetryState, /) -> None:
        """Never waits for the disk. The thread that sends may be waiting for the
        network, so another one takes back at once what a no ends. When the system
        refuses that one, the thread that sends does it once its post is over."""
        if telemetry != self._choice.made:
            ends = telemetry.choice != "on" or agreed(telemetry, self._shown)
            self._choice = LastChoice(telemetry, self._choice.ended + ends)
            self.wake()
            if telemetry.choice != "on":
                other = Thread(target=self._take_back_undrawn, name=NAME, daemon=True)
                with suppress(RuntimeError):
                    other.start()

    def _take_back_undrawn(self) -> None:
        """Run late, it finds the code of the next yes, which stays."""
        with self._drawing:
            if self._drawn_for.ended < self._choice.ended:
                self._take_back()

    def wake(self) -> None:
        """For a new report or another choice of the person. A wait after a failure
        stays as long as it was."""
        self._woken.set()

    def stop(self) -> None:
        """Wait up to the disk retry limit for cleanup, never for the network. When the
        system refuses another thread, the cleanup runs on this one."""
        self._stopped = True
        self._woken.set()
        closing = Thread(target=self._close, name=NAME, daemon=True)
        try:
            closing.start()
        except RuntimeError:
            self._close()
        else:
            closing.join(disk.TRIES * disk.STEP)

    def _close(self) -> None:
        with self._drawing:
            undrawn = self._drawn_for != self._choice or self._installation.id is None
            if undrawn and (self._choice.ended or self._shown is not None):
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
        the next turn. The sound runs between the queue and the envelope."""
        self._settle(self._choice)
        if self._stopped:
            return 0.0
        oldest = None if self._shown is None else self._oldest()
        if (server := self._server) is None or oldest is None:
            return math.inf
        wait = self._try_at - monotonic()
        if wait > 0:
            return wait
        sleep(PAUSE)
        self._send(server, *oldest)
        return 0.0

    def _settle(self, choice: LastChoice, /) -> None:
        if choice.ended > self._settled.ended:
            self._take_back()
        if self._installation.id is None and agreed(choice.made, self._shown):
            with self._drawing:
                self._installation.draw(
                    lambda: not self._stopped and self._choice == choice
                )
                self._drawn_for = choice
        self._settled = choice

    def _take_back(self) -> None:
        self._installation.forget()
        self._spool.clear()

    def _oldest(self) -> tuple[Report, dict[str, Json]] | None:
        """The others are read only for who asked and for the code, without what makes
        them long: the sound runs beside this, and each new report comes here."""
        oldest: tuple[Report, dict[str, Json]] | None = None
        for data in self._spool.waiting():
            if oldest is not None:
                data |= {"steps": [], "noted": [], "opened": None}
            report = Report.read({n: _resting(each) for n, each in data.items()})
            if report is not None and self._may(report):
                oldest = oldest or (report, data)
            else:
                self._spool.drop(str(data["id"]))
        return oldest

    def _send(self, server: Server, report: Report, data: dict[str, Json], /) -> None:
        now = time()
        envelope = report.envelope(now)

        def may() -> bool:
            return self._may(report) and self._choice is self._settled

        try:
            if not may():
                raise Withdrawn
            if self._stopped:
                return
            status, asked = server.post(envelope, may)
        except Withdrawn:
            if self._choice is self._settled:
                self._spool.drop(report.id)
            return
        wait = min(asked, LONGEST_ASKED)
        if status is not None and status // 100 == 2:
            self._keep_copy(data, now)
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

    def _keep_copy(self, data: dict[str, Json], at: float, /) -> None:
        """A no during the post has taken the report from the queue, and the copy of
        what left comes from there. It goes back as it waited, so it fits again."""
        if self._choice is not self._settled:
            self._spool.put(data)
        self._spool.sent(str(data["id"]), at)

    def _after_a_failure(self) -> float:
        wait = RETRIES[min(self._failures, len(RETRIES) - 1)]
        self._failures += 1
        return wait
