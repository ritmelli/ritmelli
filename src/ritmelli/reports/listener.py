"""The journal records that open a report, on their way to one. The last ones also stay
in memory, for a report a person asks for, whatever the person chose."""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from time import sleep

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
from ritmelli.reports.spool import PAUSE

MOST_STEPS = Constant(
    300, "steps", why="Equal ones become one before a report takes its last 30."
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
    noted: deque[Raw] = field(default_factory=lambda: deque(maxlen=int(MOST_NOTED)))

    def hear(self, record: Raw, /) -> None:
        """The sound runs between two records."""
        self.noted.append(record)
        with quietly():
            if self._may():
                sleep(PAUSE)
                if self.reports.open(record, self.gather()):
                    self.wake()

    def gather(self) -> Context:
        """What the app knows now. With no yes it has no code of the installation, also
        while the sender did not take it back yet. Reads a copy of what is noted: the
        journal may hand another record meanwhile."""
        return Context(
            written_by=self.now,
            text=self.shown,
            installation=self.installation.id if self._may() else None,
            steps=recent(int(MOST_STEPS)),
            state=self.keeper.snapshot().state,
            meter=meter(),
            counted=diagnostics.counted(),
            noted=[(each, self.now) for each in tuple(self.noted)],
        )

    def _may(self) -> bool:
        telemetry = self.keeper.snapshot().state[TelemetryState]
        return self.installation.may(telemetry, self.shown)
