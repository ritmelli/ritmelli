"""The run before this one, as the journal kept it, for the reports about it."""

from collections.abc import Sequence
from datetime import datetime
from typing import NamedTuple

from ritmelli import diagnostics
from ritmelli.diagnostics.journal import MOST_OPENED
from ritmelli.kernel import Constant, State
from ritmelli.machine.aftermath.start import FIRST_S
from ritmelli.reports.allowlist import Raw
from ritmelli.reports.compose import Context, WrittenBy
from ritmelli.reports.limits import DAY_ONE

STEPS_READ = Constant(
    300, "steps", why="Equal ones become one before a report takes the last of them."
)
LOOKING = Constant(
    40.0, "s", why="On top of FIRST_S, for the app to open and its readers to end."
)
LOOKED_UP = {"updater": "updater", "mic_setup": "mic_setup", "mic_check": "mic_setup"}
UNSAID = WrittenBy("", "", "")


class Before(NamedTuple):
    by: WrittenBy
    start: Raw
    steps: Sequence[Raw]
    opened: tuple[Raw, ...]
    last: Raw

    def known(self, now: Context, /) -> Context:
        """Nothing kept the state of that run, its meter or what it counted."""
        ran = now._replace(written_by=self.by, steps=self.steps)
        return ran._replace(state=State(), meter=None, counted={})


OLDER_RUN = Before(UNSAID, {}, (), (), {})


def run_before() -> Before | None:
    """One that does not say its build, as one from the source, goes by UNSAID. Only a
    person can ask for what it told: a report of its own says which code broke."""
    was = diagnostics.previous()
    if was is None:
        return None
    by = UNSAID
    match was.start:
        case {"version": str(version), "commit": str(commit)}:
            by = WrittenBy(version, commit, was.start.get("windows") or "")
        case _:
            pass
    steps = [each for each in was.last if each.get("kind") == "step"]
    last = (was.start, *was.last)[-1]
    return Before(by, was.start, steps[-int(STEPS_READ) :], was.opened, last)


def ended_by(record: Raw, before: Before | None, /) -> Before | None:
    """The run that a native crash of the app ended, None for any other record. Windows
    tells it only to a later run. The app reads no run older than the one before, so the
    crash of one goes by OLDER_RUN."""
    if record["kind"] != "crash" or record["process"] != "app":
        return None
    same = before and before.start.get("pid") == record["numbers"].get("pid")
    return before if same else OLDER_RUN


def told_late(record: Raw, /) -> bool:
    """Whether the app told it at a later look: a native crash, or an error that the
    update task or the mic setup left. Its hour is the one of the look."""
    left = record["kind"] == "fault" and record["process"] in LOOKED_UP
    return left or record["kind"] == "crash"


def earliest(record: Raw, before: Before | None, /) -> datetime | None:
    """When what was told late can have happened, None for any other record. A run
    before that lived past its own look would have told what is older than itself. Not
    so when its reader of this record broke, or the bookmarks, which its last errors may
    no longer show. With no such run nobody knows, and no yes is that old."""
    if not told_late(record):
        return None
    if before is None or before.by == UNSAID:
        return DAY_ONE
    reader = LOOKED_UP[record["process"]] if record["kind"] == "fault" else "crashes"
    places = [each.get("where") for each in before.opened]
    broke = any(f"aftermath.{each}" in places for each in (reader, "bookmarks"))
    looked = before.last["up"] > FIRST_S + LOOKING and len(places) < MOST_OPENED
    began = datetime.fromisoformat(before.start["at"])
    return began if looked and not broke else DAY_ONE
