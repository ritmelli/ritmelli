"""The journal records that open a report, on their way to one. The last ones also stay
in memory, for a report a person asks for, whatever the person chose."""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic, sleep

from ritmelli import diagnostics
from ritmelli.audio.run import meter
from ritmelli.diagnostics.steps import recent
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.kernel import Constant
from ritmelli.kernel.keeper import Keeper
from ritmelli.reports.allowlist import Raw
from ritmelli.reports.compose import MOST_NOTED, Context, Reports, WrittenBy, quietly
from ritmelli.reports.installation import Installation
from ritmelli.reports.limits import Limits
from ritmelli.reports.run_before import (
    STEPS_READ,
    UNSAID,
    Before,
    earliest,
    ended_by,
    run_before,
    told_late,
)
from ritmelli.reports.spool import PAUSE

LONGEST_READ = Constant(
    1.0, "s", why="A disk that refuses each write would hold the window for 10 s."
)


@dataclass
class Listener:
    """Notes each record that opens a report, and only then asks for the yes. With none
    it stops there: nothing goes to the disk, and no place of the day is taken."""

    keeper: Keeper
    installation: Installation
    shown: str
    now: WrittenBy
    reports: Reports
    limits: Limits
    wake: Callable[[], None]
    noted: deque[tuple[Raw, WrittenBy]] = field(
        default_factory=lambda: deque(maxlen=int(MOST_NOTED))
    )
    began: datetime = field(default_factory=lambda: datetime.now(UTC))
    before: Before | None = field(default_factory=run_before)

    def read_before(self) -> None:
        """What broke the run before this one opens a report once: what came after the
        last record that got this far. What that run told late, it heard itself, and a
        run that does not say its build is only noted. Called before the sound. Past
        LONGEST_READ it takes no other record."""
        before = self.before
        if before is None:
            return
        self.noted.extend((each, before.by) for each in before.opened)
        last, until = self.limits.last, monotonic() + LONGEST_READ
        for record in before.opened:
            if monotonic() > until:
                return
            with quietly():
                at = datetime.fromisoformat(record["at"])
                new = not told_late(record) and (last is None or last < at)
                if new and before.by != UNSAID and self._may(at):
                    self.reports.open(record, before.known(self.gather()))

    def hear(self, record: Raw, /) -> None:
        """The sound runs between two records. The crash that ended the run before is
        newer than its last record and than any yes from before this run."""
        ended = ended_by(record, self.before)
        by = ended.by if ended else self.now
        self.noted.append((record, by))
        with quietly():
            happened = self.began if ended else earliest(record, self.before)
            if by != UNSAID and self._may(happened):
                sleep(PAUSE)
                context = self.gather()
                if ended:
                    context = ended.known(context)
                    record = record | {"up": ended.last["up"]}
                if self.reports.open(record, context):
                    self.wake()

    def gather(self) -> Context:
        """What the app knows now. With no yes it has no code, also while the sender did
        not take it back yet. It reads a copy of `noted`: the journal may add to it."""
        return Context(
            written_by=self.now,
            text=self.shown,
            installation=self.installation.id if self._may() else None,
            steps=recent(int(STEPS_READ)),
            state=self.keeper.snapshot().state,
            meter=meter(),
            counted=diagnostics.counted(),
            noted=tuple(self.noted),
        )

    def _may(self, happened: datetime | None = None, /) -> bool:
        """Whether the person says yes now, and did when it happened, None for now."""
        telemetry = self.keeper.snapshot().state[TelemetryState]
        yes = self.installation.may(telemetry, self.shown)
        since = self.installation.since if yes else None
        return since is not None and (happened is None or since < happened)
