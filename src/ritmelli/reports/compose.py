"""A journal record, or a person who asks, becomes a report in the spool. Only what the
allowlist, the trace and the outline let out goes in, and no exact hour does: two of
them would tell how long a track is."""

import json
import uuid
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from functools import partial
from time import sleep
from typing import Literal, NamedTuple

from ritmelli import diagnostics
from ritmelli.audio.core.meters import Meter
from ritmelli.diagnostics.calls import stamped
from ritmelli.kernel import Constant, State
from ritmelli.kernel.codec import decode
from ritmelli.machine.build import Build
from ritmelli.ports.reports.effects import RefusedReason
from ritmelli.reports.allowlist import Kept, Raw, rounded
from ritmelli.reports.limits import Limits
from ritmelli.reports.outline import Outline
from ritmelli.reports.report import Fault, Frame, Opened
from ritmelli.reports.spool import PAUSE, Spool
from ritmelli.reports.trace import Trace

MOST_NOTED = Constant(5, "records", why="The last errors before the person asked.")
MOST_DRAFT = Constant(
    50 * 1024, "bytes", why="With the words of the person, the spool never cuts it."
)
DEVICES = ("phone.", "public.")


class WrittenBy(NamedTuple):
    version: str
    commit: str
    windows: str


class Context(NamedTuple):
    """What the app knows when it makes a report. `written_by` is the run that wrote the
    record, the one that a native crash ended, or the one of now for a draft, and the
    steps are of the same run. `text` is the version of the usage text the app shows.
    Only a draft takes the records of `noted`, the newest last."""

    written_by: WrittenBy
    text: str
    installation: str | None
    steps: Sequence[Raw]
    state: State
    meter: Meter | None
    counted: Mapping[str, tuple[int, Raw]]
    noted: Sequence[tuple[Raw, WrittenBy]]


@contextmanager
def quietly() -> Generator[None]:
    """The report of an error never becomes another error: one in here only counts."""
    try:
        yield
    except Exception:
        diagnostics.reason("reports.failed")


def _timed(steps: Sequence[Raw], up: float, /) -> Kept[list[Raw]]:
    """`ago` counts back from the newest of the record and the steps. The step that
    failed ends after its fault, and the run after a crash is the one that records it.
    A step with a name that only another build has would make the report unreadable."""
    newest = max([up, *(each["up"] for each in steps)])
    timed = [each | {"ago": rounded(newest - each["up"])} for each in steps]
    kept, left_out = Kept.of_steps(timed)
    return Kept([each for each in kept if "name" in each], left_out)


class Reports:
    def __init__(self, spool: Spool, limits: Limits, build: Build, /) -> None:
        self._spool = spool
        self._limits = limits
        self._build = build
        self._kept: set[str] = set()

    def open(self, record: Raw, context: Context, /) -> bool:
        """Whether the record is now a report in the spool."""
        with quietly():
            fields, left_out, grouping = self._told(record, context.written_by)
            if not fields:
                return False
            key, at = " ".join(grouping), datetime.fromisoformat(record["at"])
            who = "device" if record.get("where", "").startswith(DEVICES) else "app"
            seen = self._limits.take(key, at, who, 1 + record.get("more", 0))
            own = {"seen": seen, "opened": fields}
            report = partial(self._report, record, context, left_out, own)
            return seen is not None and self._put(key, report)
        return False

    def draft(self, context: Context, /) -> Raw | None:
        """The report a person asked for, as it would leave, or None when it failed."""
        noted: list[Raw] = []
        left_out = 0
        for record, by in context.noted[-int(MOST_NOTED) :]:
            stay = len(record)
            with quietly():
                at = {"at": Kept.hour(record["at"])}
                fields, stay, _ = self._told(record, by)
                other = {} if by == context.written_by else by._asdict()
                noted += [fields | at | other] if fields else []
            left_out += stay
        with quietly():
            own = {"by_person": True, "noted": noted}
            draft = self._report(stamped({}), context, left_out, own)
            while len(json.dumps(draft)) > MOST_DRAFT:
                draft["left_out"] += len(noted.pop(0))
            return draft

    def keep(self, draft: Raw, said: str, /) -> Literal["kept"] | RefusedReason:
        """The draft goes as the person read it, with what they wrote, if anything. A
        draft it kept before gives the same answer, and what they wrote first stays."""
        with quietly():
            key, now = draft["id"], datetime.fromisoformat(stamped({})["at"])
            if key in self._kept:
                return "kept"
            if self._limits.take(key, now, "person", draft["seen"]) is None:
                return "limit"
            if self._put(key, lambda: {**draft, "said": said or None}):
                self._kept.add(key)
                return "kept"
        return "unsaved"

    def _put(self, key: str, report: Callable[[], Raw], /) -> bool:
        kept = False
        try:
            kept = self._spool.put(report())
        finally:
            if not kept:
                self._limits.give_back(key)
        return kept

    def _told(self, record: Raw, by: WrittenBy, /) -> tuple[Raw, int, list[str]]:
        """The fields that may leave, how many stay and what groups the record. None
        leaves when the allowlist does not take its kind or its process."""
        fields, left_out = Kept.of_record(record)
        opened = decode(Opened, fields)
        if not isinstance(opened, Opened):
            return {}, len(record), []
        same_build = by.commit == self._build.commit
        if record["kind"] == "fault":
            fault, changed = Trace.of(record["fault"], record["process"], same_build)
            frames = tuple(Frame(**each) for each in fault["frames"])
            opened = replace(opened, fault=Fault(fault["type"], frames))
            fields["fault"] = fault
            left_out += changed
        if record["kind"] == "stall":
            stacks, changed = Trace.of_stall(record["threads"], same_build)
            fields |= stacks
            left_out += changed
        return fields, left_out, opened.grouping()

    def _report(self, moment: Raw, context: Context, left_out: int, own: Raw, /) -> Raw:
        steps = _timed(context.steps, moment["up"])
        sleep(PAUSE)
        outline = Outline.of(context.state, context.meter)
        counted = Kept.of_counted(context.counted)
        left_out += steps.left_out + outline.left_out + counted.left_out
        return {
            "format": 1,
            "id": uuid.uuid4().hex,
            "at": Kept.hour(moment["at"]),
            "by_person": False,
            "said": None,
            "text": context.text,
            **context.written_by._asdict(),
            "channel": self._build.channel,
            "installation": context.installation,
            "seen": 1,
            "left_out": left_out,
            "opened": None,
            "noted": [],
            "steps": steps.fields,
            "outline": outline.fields,
            "sound": outline.sound,
            "counted": counted.fields,
        } | own
