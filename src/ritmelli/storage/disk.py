import json
import os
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


def write(path: Path, data: Json, /) -> None:
    write_bytes(path, encoded(data))


def encoded(data: Json, /) -> bytes:
    return json.dumps(data, indent=1).encode()


def write_bytes(path: Path, data: bytes, /) -> None:
    rewrite(path, lambda: data)


def _fill(file: int | str, data: bytes, /) -> None:
    with open(file, "wb") as opened:
        opened.write(data)
        opened.flush()
        os.fsync(opened.fileno())


def rewrite(path: Path, made: Callable[[], bytes], /) -> None:
    """made gives the bytes to write, from the file at path when they depend on it. It
    runs again right before each swap. While it gives other bytes, they are written
    first. The time of both counts in the wait for a swap that is refused."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data: bytes | PermissionError = made()
    handle, temporary = tempfile.mkstemp(
        prefix=f"{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        _fill(handle, data)
        spent = 0.0
        for tried in count(1):
            began = time.perf_counter()
            latest = made()
            spent += time.perf_counter() - began
            last = tried * STEP + spent >= TRIES * STEP
            if latest == data:
                try:
                    os.replace(temporary, path)
                    return
                except PermissionError:
                    if last:
                        raise
            elif last and isinstance(data, PermissionError):
                raise data
            elif last:
                raise TimeoutError(f"{path.name} keeps changing")
            else:
                began = time.perf_counter()
                try:
                    _fill(temporary, latest)
                    data = latest
                except PermissionError as refused:
                    data = refused
                spent += time.perf_counter() - began
            time.sleep(STEP)
    except BaseException:
        Path(temporary).unlink()
        raise
