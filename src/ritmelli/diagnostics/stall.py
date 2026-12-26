"""A part of the app that is alive and does not go on. It raises no error, so what tells
where it stands is the stack of its thread, next to those of the others."""

import sys
import threading
from collections.abc import Callable
from itertools import islice
from traceback import walk_stack
from typing import Any, LiteralString

from ritmelli.diagnostics.calls import tell
from ritmelli.diagnostics.trace import walked

MOST_THREADS = 24
MOST_LINES = 12


def _threads(stuck: int | None, /) -> list[dict[str, Any]]:
    """The stuck one comes first, so the limit never leaves it out. When nobody knows
    which it is there is no limit, since it is one of them. A thread that `threading`
    does not know has no name. The frames stay in no variable: this function is in one
    of them, and that cycle would hold what each thread had."""
    interpreter: Any = sys
    names = {each.ident: each.name for each in threading.enumerate()}
    return [
        ({"name": names[ident]} if ident in names else {})
        | ({"stuck": True} if ident == stuck else {})
        | {"frames": walked(islice(walk_stack(top), MOST_LINES))[::-1]}
        for ident, top in sorted(
            interpreter._current_frames().items(), key=lambda each: each[0] != stuck
        )[: MOST_THREADS if stuck else None]
    ]


def stall(
    rule: LiteralString,
    /,
    *,
    opens: bool,
    thread: int | None,
    job: str | None = None,
    still: Callable[[], bool] = lambda: True,
    **numbers: float,
) -> bool:
    """`thread` is the ident of the stuck one, None when nobody knows which it is. `job`
    is the name of the command, the event or the effect that holds it. `still` is asked
    once the lines are taken. When it no longer holds they may be those of another job,
    so nothing is told. Says whether it was told."""
    threads = _threads(thread)
    if not still():
        return False
    record = {"kind": "stall", "opens": opens, "code": rule, "numbers": numbers}
    held = {"job": job} if job else {}
    tell(record | held | {"threads": threads})
    return True
