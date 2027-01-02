import json
import math
import os
import re
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from itertools import count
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
    error: OSError | None = None


type Content = bytes | Unreadable | None


def contents(path: Path, tries: float = 1, /) -> Content:
    """The tries after the first wait for a program that holds the file to let go."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        if tries > 1 and isinstance(error, PermissionError):
            time.sleep(STEP)
            return contents(path, tries - 1)
        return Unreadable(str(error), error)


def parsed(content: Content, /) -> Json | Unreadable | None:
    if not isinstance(content, bytes):
        return content
    try:
        data: Json = json.loads(re.sub("\r\n?", "\n", content.decode()))
    except ValueError as error:
        return Unreadable(str(error))
    return Unreadable("its JSON is null") if data is None else data


def read(path: Path, /) -> Json | Unreadable | None:
    return parsed(contents(path))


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


def write(path: Path, data: Json, /) -> None:
    write_bytes(path, encoded(data))


def encoded(data: Json, /) -> bytes:
    return json.dumps(data, indent=1).encode()


def write_bytes(path: Path, data: bytes, /) -> None:
    rewrite(path, lambda: data, math.inf)


def _fill(file: int | str, data: bytes, /) -> None:
    with open(file, "wb") as opened:
        opened.write(data)
        opened.flush()
        os.fsync(opened.fileno())


def create(path: Path, data: bytes, /) -> None:
    """Fails with FileExistsError, and writes nothing, where there is a file already.
    The new file stays open until its bytes are in, so no program can hold it first."""
    handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        _fill(handle, data)
    except BaseException:
        path.unlink()
        raise


def rewrite(
    path: Path,
    made: Callable[[], bytes],
    wait: float,
    before: Callable[[], object] = lambda: None,
    /,
) -> None:
    """made gives the bytes to write, from the file at path when they depend on it. It
    runs again right before each swap. While it gives other bytes, they are written
    first. The tries end at TRIES, or once wait seconds passed since the first write. No
    rewrite starts after that, and a file that is ready still gets a last swap. Each try
    of the swap calls before first, and a PermissionError there refuses the try too."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data: bytes | None = made()
    handle, temporary = tempfile.mkstemp(
        prefix=f"{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        _fill(handle, data)
        end, refused = time.perf_counter() + wait, None
        for tried in count(1):
            latest = made()
            last = tried == TRIES or time.perf_counter() + STEP >= end
            if latest == data:
                try:
                    before()
                    os.replace(temporary, path)
                    return
                except PermissionError as error:
                    refused = error
            elif not last:
                try:
                    _fill(temporary, latest)
                    data, refused = latest, None
                except PermissionError as error:
                    data, refused = None, error
            if last:
                raise refused or TimeoutError(f"{path.name} keeps changing")
            time.sleep(STEP)
    except BaseException:
        Path(temporary).unlink()
        raise
