import json
import os
import tempfile
import time
from collections import abc
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json

TRIES = Constant(
    100,
    "tries",
    why="With STEP between two, the 1 s v0.7.0 gave another program to let go of a file.",
)
STEP = Constant(0.01, "s", why="Between two tries of a swap that Windows refuses.")


@dataclass(frozen=True)
class Unreadable:
    reason: str


type Snapshot = tuple[bytes, int, int, int]
type Held = Snapshot | Unreadable | None
Before = abc.Callable[[Snapshot], object]


def _stamp(data: bytes, info: os.stat_result) -> Snapshot:
    return data, info.st_dev, info.st_ino, info.st_mtime_ns


def contents(path: Path, previous: Snapshot | None = None, /) -> Held:
    """On refusal, compare the current stamp using the last saved bytes as fallback."""
    try:
        with path.open("rb") as file:
            return _stamp(file.read(), os.fstat(file.fileno()))
    except OSError as error:
        if previous:
            with suppress(OSError):
                return _stamp(previous[0], path.stat())
        return None if isinstance(error, FileNotFoundError) else Unreadable(str(error))


def read(path: Path, /) -> Json | Unreadable | None:
    try:
        data: Json = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        return Unreadable(str(error))
    return Unreadable("its JSON is null") if data is None else data


def versioned(
    data: Json, version: int, shape: Mapping[str, type], /
) -> dict[str, Json] | Unreadable:
    if not isinstance(data, dict):
        return Unreadable("it is not a JSON object")
    found = data.get("version")
    if not isinstance(found, int) or isinstance(found, bool) or found < 1:
        return Unreadable("it has no version that is a whole number from 1")
    if found > version:
        return Unreadable(f"its version {found} is newer than {version}")
    for key, kind in shape.items():
        if key not in data:
            return Unreadable(f"it has no {key}")
        if not isinstance(data[key], kind):
            return Unreadable(f"its {key} is not a {kind.__name__}")
    return data


def write(path: Path, data: Json, /, *before: Before) -> None:
    write_bytes(path, json.dumps(data, indent=1).encode(), *before)


def write_bytes(path: Path, data: bytes, /, see: Before | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        prefix=f"{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        before = partial(see, _stamp(data, os.stat(temporary))) if see else lambda: None
        for _ in range(int(TRIES) - 1):
            with suppress(PermissionError):
                before()
                os.replace(temporary, path)
                return
            time.sleep(STEP)
        before()
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink()
        raise
