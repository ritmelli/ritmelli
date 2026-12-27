"""What the app tells about itself, mostly what went wrong. A call never raises: it
hands a record to the destination the process chose, and with none it tells nothing. No
call here takes a text from outside but a debug id, whose form it checks: a code and a
`where` are names of the source, and the rest are numbers. `opens` says whether the
record, alone, is worth a report."""

import contextlib
import json
import math
import re
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, LiteralString

from ritmelli.diagnostics.trace import by_the_other_side, traced

type Record = dict[str, Any]

BEGAN = time.monotonic()
AGAIN_S = 60.0
DEBUG_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}-[0-9a-f]+")

_put: Callable[[Any], None] | None = None
_told: dict[tuple[object, ...], tuple[float, int]] = {}


def record_with(put: Callable[[Any], None] | None, /) -> None:
    """From now on every record goes to put, which must not raise. A step goes as the
    function that makes its record, for the thread that writes it to call."""
    global _put
    _put = put
    _told.clear()


def to_stderr() -> None:
    """The destination of a child: one line per record, its kind and then its JSON. No
    step comes here: a child runs no keeper."""

    def put(record: Record) -> None:
        with contextlib.suppress(Exception):
            sys.stderr.write(f"{record['kind']} {json.dumps(record, default=float)}\n")

    record_with(put)


def moment(at: float, up: float, /) -> Record:
    """When a record happened, from time.time() and time.monotonic()."""
    utc = datetime.fromtimestamp(at, UTC).isoformat(timespec="milliseconds")
    return {"at": utc.replace("+00:00", "Z"), "up": round(up - BEGAN, 3)}


def stamped(record: Record, /) -> Record:
    return moment(time.time(), time.monotonic()) | record


def tell(record: Record, /) -> None:
    if (put := _put) is not None:
        put(stamped({"process": "app"} | record))


def tell_later(made: Callable[[], Record], /) -> None:
    if (put := _put) is not None:
        put(made)


def described(error: BaseException, where: str, /) -> Record:
    """The record of a fault, not told yet."""
    known = getattr(error, "expected", False) is True or by_the_other_side(error)
    return {"kind": "fault", "opens": not known, "where": where, "fault": traced(error)}


def kept(record: Record, /) -> bool:
    """Tells a fault that is already data, once in AGAIN_S for each place that fails,
    with `more` for how many it left out since. False only for one it leaves out."""
    if _put is None:
        return True
    told = record["fault"]
    last = [(each["file"], each["line"]) for each in told["frames"][-1:]]
    place = (record.get("process"), record["where"], told["type"], *last)
    more, now = record.get("more", 0), time.monotonic()
    since, left_out = _told.get(place, (-math.inf, 0))
    if now - since < AGAIN_S:
        _told[place] = since, left_out + 1 + more
        return False
    _told[place] = now, 0
    more += left_out
    tell(record | ({"more": more} if more else {}))
    return True


def fault(error: BaseException, where: str, /, *, expected: bool = False) -> None:
    record = described(error, where)
    kept(record | {"opens": record["opens"] and not expected})


def reason(
    code: LiteralString, debug_id: str | None = None, /, **numbers: float
) -> None:
    """A debug id out of its form is left out, and the rest is still told."""
    named = {"debug_id": debug_id} if DEBUG_ID.fullmatch(debug_id or "") else {}
    record = {"kind": "reason", "opens": False, "code": code, "numbers": numbers}
    tell(record | named)


def health(rule: LiteralString, /, *, opens: bool, **numbers: float) -> None:
    tell({"kind": "health", "opens": opens, "code": rule, "numbers": numbers})
