"""An exception as data: its type, its lines, the last one where it broke, and a few
numbers, its own or else those of its nearest cause. Never its text: it can carry a
title, a link or a folder of the person."""

import traceback
from collections.abc import Iterable, Iterator
from functools import cache
from pathlib import Path
from types import FrameType
from typing import Any

MOST_FRAMES = 50
MOST_CAUSES = 3
PACKAGE = f"{Path(__file__).parents[1].as_posix()}/"
PYTHON = f"{Path(traceback.__file__).parent.as_posix()}/"
ROOTS = ((PACKAGE, True), ("ritmelli/", True), (PYTHON, False))
NUMBERS = {
    "errno": "errno",
    "winerror": "winerror",
    "status": "http",
    "returncode": "exit",
    "verify_code": "verify_code",
}
OTHER_SIDE = frozenset(
    "ConnectionResetError ConnectionAbortedError BrokenPipeError BadHttpMessage".split()
)


@cache
def placed(file: str, /) -> tuple[str, bool]:
    """The file with no folder of the person, and whether it is ours. In the exe, a file
    already starts at its package, and the script that opens it is only app.py."""
    path = file.replace("\\", "/").rpartition("/site-packages/")[2]
    for root, ours in ROOTS:
        if path.startswith(root):
            return path.removeprefix(root), ours
    spaced = " " in path and not path.startswith("<frozen ")
    strange = path.startswith("/") or ":" in path or spaced
    return "other" if strange else path, path == "app.py"


def walked(steps: Iterable[tuple[FrameType, int]], /) -> list[dict[str, Any]]:
    """The lines of a stack as data, in the order of the walk."""
    frames: list[dict[str, Any]] = []
    for frame, line in steps:
        file, ours = placed(frame.f_code.co_filename)
        name = frame.f_code.co_name
        frames.append({"file": file, "function": name, "line": line, "ours": ours})
    return frames


def _link(error: BaseException, /) -> dict[str, Any]:
    frames = walked(traceback.walk_tb(error.__traceback__))
    return {"type": type(error).__name__, "frames": frames[-MOST_FRAMES:]}


def _causes(error: BaseException, /) -> Iterator[BaseException]:
    seen = [error]
    while len(seen) <= MOST_CAUSES:
        cause = seen[-1].__cause__ or seen[-1].__context__
        if cause is None or cause in seen:
            return
        seen.append(cause)
        yield cause


def by_the_other_side(error: BaseException, /) -> bool:
    """Whether who talks to the app closed the connection, or sent a request that is no
    HTTP, with no line of ours on the way: a page closed in the middle of an answer."""
    if OTHER_SIDE.isdisjoint(kind.__name__ for kind in type(error).__mro__):
        return False
    return not any(frame["ours"] for frame in _link(error)["frames"])


def traced(error: BaseException, /) -> dict[str, Any]:
    causes = [*_causes(error)]
    numbers = {
        name: number
        for each in (*reversed(causes), error)
        for own, name in NUMBERS.items()
        if isinstance(number := getattr(each, own, None), int)
    }
    return {**_link(error), "causes": [*map(_link, causes)], "numbers": numbers}
