"""The run before this one, as the journal kept it, for the reports about it."""

from typing import NamedTuple

from ritmelli import diagnostics
from ritmelli.kernel import Constant, State
from ritmelli.reports.allowlist import Raw
from ritmelli.reports.compose import Context, WrittenBy

MOST_STEPS = Constant(
    300, "steps", why="Equal ones become one before a report takes its last 30."
)
LOOKED_UP = ("updater", "mic_setup", "mic_check")


def told_late(record: Raw, /) -> bool:
    """Whether the app told it at a later look: a native crash, or what the update task
    or the mic setup left. It can be older than the run that told it, and its hour does
    not say so."""
    return record["kind"] == "crash" or record["process"] in LOOKED_UP


class Before(NamedTuple):
    by: WrittenBy
    start: Raw
    steps: list[Raw]
    opened: tuple[Raw, ...]

    def crashed(self, record: Raw, /) -> bool:
        """Whether the record is the crash that ended that run, which Windows tells only
        to a later one."""
        same = record["kind"] == "crash" and record["numbers"].get("pid")
        return same == self.start.get("pid")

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
            before = Before(by, start, steps[-int(MOST_STEPS) :], opened)
        case _:
            pass
    return before
