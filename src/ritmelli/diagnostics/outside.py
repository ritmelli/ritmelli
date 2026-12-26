"""What comes from another process: how it ended or failed, and the records it made,
such as a line of a child, the fault that the update task left in its file or an error
of the page. Such a record is made again with only the fields the app knows. One of them
out of its shape, or a list past its limit, refuses the whole record. A shape does not
tell the name of a user from the name of a function: `ritmelli.reports` checks again
what may leave the PC."""

import json
import re
from collections.abc import Callable, Mapping
from typing import LiteralString, cast

from ritmelli.diagnostics.calls import kept, tell
from ritmelli.diagnostics.trace import MOST_CAUSES, MOST_FRAMES

type Json = dict[str, Json] | list[Json] | str | float | None
type Shape[T] = Callable[[Json], T]

LARGEST = 2**53
LONGEST = 200
MOST_NUMBERS = 12
MOST_THREADS = 24
OPTIONAL = {"more", "name", "stuck"}


def _one(fits: Callable[[Json], object], /) -> Shape[Json]:
    def read(given: Json) -> Json:
        if not fits(given):
            raise ValueError
        return given

    return read


def _text(shape: re.Pattern[str], /) -> Shape[Json]:
    return _one(
        lambda given: (
            isinstance(given, str) and len(given) <= LONGEST and shape.fullmatch(given)
        )
    )


def _list(shape: Shape[Json], most: int, /) -> Shape[Json]:
    def read(given: Json) -> Json:
        if not isinstance(given, list) or len(given) > most:
            raise ValueError
        return [shape(each) for each in given]

    return read


def _fields(shapes: Mapping[str, Shape[Json]], /) -> Shape[dict[str, Json]]:
    def read(given: Json) -> dict[str, Json]:
        if not isinstance(given, dict) or shapes.keys() - given - OPTIONAL:
            raise ValueError
        return {n: shapes[n](each) for n, each in given.items() if n in shapes}

    return read


NAME = _text(re.compile(r"[\w.<>-]+", re.ASCII))
FILE = _text(re.compile(r"<(?:frozen )?[\w.]+>|\w[\w./-]*", re.ASCII))
THREAD = _text(re.compile(r"[\w-]+|Thread-\d+ \([\w<>]+\)", re.ASCII))
CODE = re.compile(r"[a-z_]+\.[a-z_]+")
NUMBER_NAME = _text(re.compile(r"[a-z_]+"))
FLAG = _one(lambda given: isinstance(given, bool))
COUNT = _one(lambda given: isinstance(given, int) and 0 <= given <= LARGEST)
NUMBER = _one(lambda given: isinstance(given, int | float) and abs(given) <= LARGEST)


def _numbers(given: Json, /) -> Json:
    if not isinstance(given, dict) or len(given) > MOST_NUMBERS:
        raise ValueError
    for name in given:
        NUMBER_NAME(name)
    return {name: NUMBER(each) for name, each in given.items()}


FRAME = _fields({"file": FILE, "function": NAME, "line": COUNT, "ours": FLAG})
FRAMES = _list(FRAME, MOST_FRAMES)
LINK = {"type": NAME, "frames": FRAMES}
CAUSES = _list(_fields(LINK), MOST_CAUSES)
FAULT = _fields({**LINK, "causes": CAUSES, "numbers": _numbers})
THREADS = _list(
    _fields({"name": THREAD, "stuck": FLAG, "frames": FRAMES}), MOST_THREADS
)
ENDED = {"opens": FLAG, "numbers": _numbers}
CODED = {**ENDED, "code": _text(CODE)}
KINDS = {
    "fault": _fields({"opens": FLAG, "where": NAME, "more": COUNT, "fault": FAULT}),
    "reason": _fields(CODED),
    "health": _fields(CODED),
    "child": _fields({**ENDED, "process": NAME}),
    "stall": _fields({**CODED, "threads": THREADS}),
}


def child(
    process: LiteralString, /, *, opens: bool, seconds: float, **numbers: float
) -> None:
    """How a process that the app opened ended or failed, and how many seconds after it
    opened."""
    ended = {**numbers, "seconds": seconds}
    tell({"kind": "child", "opens": opens, "process": process, "numbers": ended})


def passed(process: LiteralString, record: object, /) -> bool:
    """Tells a record that process made. False for what is not one, which it does not
    tell. A fault that `kept` leaves out is still a record. A `child` keeps the process
    it names: the one that ended, such as the ffmpeg that process opened."""
    given = cast(Json, record)
    kind = given.get("kind") if isinstance(given, dict) else None
    if not isinstance(kind, str) or kind not in KINDS:
        return False
    try:
        made = {"kind": kind, "process": process, **KINDS[kind](given)}
    except ValueError:
        return False
    if kind == "fault":
        kept(made)
    else:
        tell(made)
    return True


def relayed(process: LiteralString, line: str, /) -> bool:
    """Tells the record in a line that `to_stderr` wrote in process. False for any other
    line, which is plain text of the process."""
    kind, _, record = line.partition(" ")
    if kind not in KINDS:
        return False
    try:
        given = json.loads(record)
    except (ValueError, RecursionError):
        return False
    return passed(process, given)
