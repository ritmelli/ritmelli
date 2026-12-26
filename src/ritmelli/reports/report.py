"""A report as the app keeps it on disk, and the envelope that takes it to Sentry. What
may leave the PC is chosen before: here it only gets the shape that Sentry reads."""

import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from typing import Literal

from ritmelli.kernel.codec import Json, decode
from ritmelli.reports.crash_event import Module

Numbers = Mapping[str, float | bool]
Fields = dict[str, object]


def _present(fields: Mapping[str, object], /) -> Fields:
    return {name: value for name, value in fields.items() if value is not None}


@dataclass(frozen=True)
class Frame:
    file: str
    function: str | None = None
    line: int | None = None
    ours: bool = False

    def place(self) -> str:
        line = "" if self.line is None else f":{self.line}"
        return f"{self.file}{line} {self.function or ''}".rstrip()

    def shown(self) -> Fields:
        place = {"filename": self.file, "function": self.function, "lineno": self.line}
        return _present({**place, "in_app": self.ours})


def _stacktrace(frames: Iterable[Frame], /) -> Fields:
    """Nothing when there is no frame: Sentry marks an empty stack trace as an error."""
    shown = [each.shown() for each in frames]
    return {"stacktrace": {"frames": shown}} if shown else {}


@dataclass(frozen=True)
class Raised:
    type: str
    frames: tuple[Frame, ...] = ()


@dataclass(frozen=True)
class Fault(Raised):
    causes: tuple[Raised, ...] = ()

    def oldest_first(self) -> list[Raised]:
        return [*reversed(self.causes), self]


@dataclass(frozen=True)
class Opened:
    """What opened a report, or what a report the person asked for noted. Only a noted
    one has an hour and, when another build wrote it, that build."""

    kind: Literal["fault", "reason", "health", "stall", "child", "crash"]
    process: str
    where: str | None = None
    code: str | None = None
    numbers: Numbers | None = None
    fault: Fault | None = None
    stacks: tuple[tuple[Frame, ...], ...] = ()
    module: Module | None = None
    at: str | None = None
    version: str | None = None
    commit: str | None = None
    windows: str | None = None

    def _told(self, *names: str) -> Fields:
        told = replace(self, module=self.module and self.module.shown())
        whole = asdict(told, dict_factory=lambda pairs: _present(dict(pairs)))
        return {name: whole[name] for name in names if name in whole}

    def facts(self) -> Fields:
        return self._told("kind", "process", "where", "code", "module", "numbers")

    def noted(self) -> Fields:
        """Each frame in one text: Sentry cuts a context at 8 KB."""
        chain = self.fault.oldest_first() if self.fault else []
        traces: list[Fields] = [
            {"type": each.type, "frames": [frame.place() for frame in each.frames]}
            for each in chain
        ]
        for stack in self.stacks:
            traces.append({"frames": [frame.place() for frame in stack]})
        origin = self._told("at", "version", "commit", "windows")
        return {**self.facts(), **origin, "traces": traces}

    def grouping(self) -> list[str]:
        """A crash has one also when Sentry finds its function and groups by that."""
        if self.module:
            return self.module.place(self.numbers)
        if self.fault:
            ours = tuple(each for each in self.fault.frames if each.ours)
            last = (ours or self.fault.frames)[-1:]
            places = [replace(each, line=None).place() for each in last]
            return [self.fault.type, *places]
        if self.code:
            return [self.code]
        match self.numbers:
            case {"exit": number}:
                return [self.process, str(number)]
            case _:
                return [self.process]

    def interfaces(self) -> Fields:
        if self.module:
            return self.module.interfaces(self.numbers)
        grouped: Fields = {"fingerprint": self.grouping()}
        if self.fault:
            chain = self.fault.oldest_first()
            values = [{"type": e.type, **_stacktrace(e.frames)} for e in chain]
            return {"exception": {"values": values}, **grouped}
        text = self.code or f"child.{self.process}"
        stacks = enumerate(self.stacks, 1)
        threads = [{"id": number, **_stacktrace(stack)} for number, stack in stacks]
        shown = {"logentry": {"formatted": text}, "threads": {"values": threads}}
        return {**shown, **grouped}


@dataclass(frozen=True)
class Step:
    ago: float
    name: str
    result: str | None = None
    of: str | None = None
    role: str | None = None
    ms: float | None = None
    times: int | None = None
    counted: int | None = None
    fields: Mapping[str, str | bool] | None = None

    def breadcrumb(self) -> Fields:
        """With no timestamp: two exact hours would tell how long a track is."""
        data = _present(asdict(self))
        return {"category": "step", "message": data.pop("name"), "data": data}


@dataclass(frozen=True)
class Counted:
    times: int
    numbers: Numbers


@dataclass(frozen=True)
class Report:
    """`text` is the version of the question the app shows, and `seen` how many times
    this happened since its last report."""

    format: Literal[1]
    id: str
    at: str
    by_person: bool
    text: str
    version: str
    commit: str
    channel: str
    windows: str
    seen: int
    left_out: int
    steps: tuple[Step, ...]
    outline: Mapping[str, str | float | bool]
    sound: Numbers
    counted: Mapping[str, Counted]
    opened: Opened | None = None
    noted: tuple[Opened, ...] = ()
    said: str | None = None
    installation: str | None = None

    @classmethod
    def read(cls, data: Mapping[str, Json], /) -> "Report | None":
        """None for another format, or for a field that is missing or out of shape: a
        file that another version of the app left never stops this one."""
        report = decode(cls, data)
        if not isinstance(report, Report):
            return None
        try:
            datetime.fromisoformat(report.at)
        except ValueError:
            return None
        return report

    def _contexts(self) -> Fields:
        noted = {f"noted_{n}": each.noted() for n, each in enumerate(self.noted, 1)}
        contexts = {
            "report": {"seen": self.seen, "left_out": self.left_out},
            "opened": self.opened.facts() if self.opened else None,
            "said": None if self.said is None else {"text": self.said},
            "outline": self.outline,
            "sound": self.sound,
            "counted": {code: asdict(each) for code, each in self.counted.items()},
        }
        return _present({**contexts, **noted})

    def event(self) -> Fields:
        opened = self.opened
        process = opened.process if opened else None
        tags = {"process": process, "commit": self.commit, "windows": self.windows}
        user = None if self.installation is None else {"id": self.installation}
        text = {"formatted": "report asked by the person"}
        asked: Fields = {"logentry": text, "fingerprint": [self.id]}
        never = {"settings": {"infer_ip": "never"}}
        return {
            "event_id": self.id,
            "timestamp": datetime.fromisoformat(self.at).isoformat(),
            "platform": "javascript" if process == "screen" else "python",
            "level": "info" if self.by_person else "error",
            "release": f"ritmelli@{self.version}",
            "environment": self.channel,
            "sdk": {"name": "ritmelli.python", "version": self.version, **never},
            "tags": _present({**tags, "text": self.text}),
            "breadcrumbs": {"values": [each.breadcrumb() for each in self.steps]},
            "contexts": self._contexts(),
            **_present({"user": user}),
            **(opened.interfaces() if opened else asked),
        }

    def envelope(self, now: float, /) -> bytes:
        """Built as it leaves and never kept: `sent_at` lets Sentry correct a PC whose
        clock is wrong."""
        event = json.dumps(self.event())
        sent_at = datetime.fromtimestamp(now, UTC).isoformat()
        head = json.dumps({"event_id": self.id, "sent_at": sent_at})
        item = json.dumps({"type": "event", "length": len(event)})
        return f"{head}\n{item}\n{event}\n".encode()
