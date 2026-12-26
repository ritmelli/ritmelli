import json
import os
import tempfile
import time
from collections.abc import Callable, Mapping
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
STEP = Constant(0.01, "s", why="Between two tries of a file that Windows refuses.")


@dataclass(frozen=True)
class Unreadable:
    reason: str


def _patiently[T](act: Callable[[], T], tries: int, /) -> T:
    for _ in range(tries - 1):
        with suppress(PermissionError):
            return act()
        time.sleep(STEP)
    return act()


def read(path: Path, /, tries: int = 1) -> Json | Unreadable | None:
    try:
        return parsed(read_bytes(path, tries))
    except FileNotFoundError:
        return None
    except OSError as error:
        return Unreadable(str(error))


def parsed(data: bytes, /) -> Json | Unreadable:
    try:
        found: Json = json.loads(data.decode().replace("\r\n", "\n"))
    except ValueError as error:
        return Unreadable(str(error))
    return Unreadable("its JSON is null") if found is None else found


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


def read_bytes(path: Path, tries: int, /) -> bytes:
    return _patiently(path.read_bytes, tries)


def write(path: Path, data: Json, /) -> None:
    write_bytes(path, json.dumps(data, indent=1).encode())


def write_bytes(path: Path, data: bytes, /) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        prefix=f"{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        _patiently(partial(os.replace, temporary, path), int(TRIES))
    except BaseException:
        Path(temporary).unlink()
        raise
