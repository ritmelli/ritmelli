import json
import re
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache, partial
from pathlib import Path
from time import monotonic
from typing import Any, Literal, NamedTuple

from ritmelli.kernel import Role
from ritmelli.kernel.codec import Json, decode
from ritmelli.transports.screen import PAGE, ui_folder

HOUR = 3600.0
MOST_AN_HOUR = 60
LONGEST_BODY = 64 * 1024
LONGEST_LINE = 500
FRAMES = 50
CAUSES = 3
TYPES = frozenset(
    "AbortError AggregateError ConstraintError DataCloneError EncodingError"
    " EvalError HierarchyRequestError IndexSizeError InternalError InvalidAccessError"
    " InvalidCharacterError InvalidNodeTypeError InvalidStateError LoadError"
    " NetworkError NotAllowedError NotFoundError NotReadableError NotReady"
    " NotSupportedError OperationError QuotaExceededError RangeError ReferenceError"
    " SecurityError SyntaxError TimeoutError TypeError URIError UnknownError".split()
)
OURS = rf"http://[^/]+{PAGE}src/"
PLACE = re.compile(
    r"(?:at (?:async )?(?:(?P<called>.+?)(?: \[as .+\])? \()?"
    r"|(?P<named>.*)@)"
    rf"{OURS}(?P<file>.+):(?P<line>\d+):\d+\)?"
)
NOT_LOADED = re.compile(rf"@{OURS}.+:0:0")
WORD = re.compile(r"\w+")
ANONYMOUS = "<anonymous>"


@dataclass
class Thrown:
    type: str
    stack: tuple[str, ...]

    def __post_init__(self) -> None:
        self.stack = tuple(
            line if len(line) <= LONGEST_LINE else "" for line in self.stack
        )


@dataclass
class Told:
    how: Literal["error", "rejection", "load", "ready"]
    chain: tuple[Thrown, ...]


class Source(NamedTuple):
    lines: int
    words: frozenset[str]


Read = Callable[[str], Source | None]


def _files(src: Path, /) -> dict[str, Path]:
    found = [*src.rglob("*.js"), *src.rglob("*.css")]
    return {path.relative_to(src).as_posix(): path for path in found}


def _source(files: dict[str, Path], file: str, /) -> Source | None:
    try:
        text = files[file].read_text("utf-8")
    except (KeyError, OSError, UnicodeDecodeError):
        return None
    return Source(text.count("\n") + 1, frozenset(WORD.findall(text)))


def _told(body: bytes, /) -> Told | None:
    try:
        given: Json = json.loads(body)
        told = decode(Told, given) if isinstance(given, dict) else None
    except (ValueError, RecursionError):
        return None
    return told if isinstance(told, Told) and told.chain else None


def _frame(line: str, read: Read, /) -> dict[str, Any] | None:
    if not (place := PLACE.fullmatch(line.strip())):
        return None
    source, number = read(place["file"]), int(place["line"])
    if not source or number > source.lines:
        return None
    name = (place["called"] or place["named"] or "").rstrip("/<")
    last = re.split(r"\W", name)[-1]
    return {
        "file": place["file"],
        "function": last if last in source.words else ANONYMOUS,
        "line": number,
        "ours": True,
    }


def _checked(thrown: Thrown, read: Read, /) -> dict[str, Any]:
    frames = [f for line in thrown.stack[:FRAMES] if (f := _frame(line, read))]
    kind = thrown.type if thrown.type in TYPES else "Error"
    return {"type": kind, "frames": frames[::-1]}


def _opens(role: Role, kind: str, frames: list[dict[str, Any]], /) -> bool:
    if kind == "AbortError":
        return False
    if role is Role.PC or kind == "SyntaxError":
        return True
    return kind != "LoadError" and any(frame["line"] for frame in frames)


def _record(told: Told, role: Role, /) -> dict[str, Any] | None:
    read = cache(partial(_source, _files(ui_folder() / "src")))
    first, *causes = [_checked(each, read) for each in told.chain[: CAUSES + 1]]
    stack = told.chain[0].stack
    if stack and not first["frames"] and not NOT_LOADED.fullmatch(stack[0]):
        return None
    return {
        "kind": "fault",
        "opens": _opens(role, first["type"], first["frames"]),
        "where": f"{role.value}.{told.how}",
        "fault": {**first, "causes": causes, "numbers": {}},
    }


class PageFaults:
    """Turns what a page tells of an error that nothing caught into a record: its
    type, and each place of its stack that is in a file of ui/src, the one that
    broke last. Any device of the home network can tell one, so each text of the
    record is in our files or in a list of ours, and none comes from the request."""

    def __init__(self) -> None:
        self._taken = {pc: deque[float](maxlen=MOST_AN_HOUR) for pc in (True, False)}

    def take(self, body: bytes, role: Role, /) -> dict[str, Any] | None:
        taken, now = self._taken[role is Role.PC], monotonic()
        full = len(taken) == MOST_AN_HOUR and now - taken[0] < HOUR
        told = None if full or len(body) > LONGEST_BODY else _told(body)
        record = _record(told, role) if told else None
        if record:
            taken.append(now)
        return record
