"""An exception as data: its type, its lines, the last one where it broke, and a few
numbers. Never its text: it can carry a title, a link or a folder of the person."""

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


def traced(error: BaseException, /) -> dict[str, Any]:
    given = {name: getattr(error, own, None) for own, name in NUMBERS.items()}
    return {
        **_link(error),
        "causes": [_link(cause) for cause in _causes(error)],
        "numbers": {name: n for name, n in given.items() if isinstance(n, int)},
    }
