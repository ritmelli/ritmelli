"""The run before this one, as the journal kept it, for the reports about it."""

from datetime import datetime
from typing import NamedTuple

from ritmelli import diagnostics
from ritmelli.kernel import Constant, State
from ritmelli.reports.allowlist import Raw
from ritmelli.reports.compose import Context, WrittenBy
from ritmelli.reports.limits import DAY_ONE

STEPS_READ = Constant(
    300, "steps", why="Equal ones become one before a report takes the last of them."
)
LOOKED_UP = ("updater", "mic_setup")


class Before(NamedTuple):
    by: WrittenBy
    start: Raw
    steps: list[Raw]
    opened: tuple[Raw, ...]

    def crashed(self, record: Raw, /) -> bool:
        """Whether the record is the crash that ended that run, which Windows tells only
        to a later one."""
        pid = self.start.get("pid")
        return record["kind"] == "crash" and record["numbers"].get("pid") == pid

    def known(self, now: Context, /) -> Context:
        """Nothing kept the state of that run, its meter or what it counted."""
        ran = now._replace(written_by=self.by, steps=self.steps)
        return ran._replace(state=State(), meter=None, counted={})


def run_before() -> Before | None:
    """None too when that run does not say its build, as one from the source: a report
    says which code broke."""
    before = None
    match diagnostics.previous():
        case (
            {"version": str(version), "commit": str(commit)} as start,
            _,
            _,
            last,
            opened,
        ):
            by = WrittenBy(version, commit, str(start.get("windows") or ""))
            steps = [each for each in last if each.get("kind") == "step"]
            before = Before(by, start, steps[-int(STEPS_READ) :], opened)
        case _:
            pass
    return before


def told_late(record: Raw, /) -> bool:
    """Whether the app told it at a later look: a native crash, or what the update task
    or the mic setup left. Its hour is the one of the look."""
    return record["kind"] == "crash" or record["process"] in LOOKED_UP


def earliest(record: Raw, before: Before | None, /) -> datetime | None:
    """When what was told late can have happened, None for any other record. The run
    before would have told what is older than itself. With no such run nobody knows, and
    no yes is that old."""
    if not told_late(record):
        return None
    return datetime.fromisoformat(before.start["at"]) if before else DAY_ONE
