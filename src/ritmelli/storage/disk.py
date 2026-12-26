import json
import os
import tempfile
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from functools import cache, partial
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


type Held = bytes | Unreadable | None


def _patiently[T](act: Callable[[], T], tries: float, /) -> T:
    for _ in range(int(tries) - 1):
        with suppress(PermissionError):
            return act()
        time.sleep(STEP)
    return act()


def contents(path: Path, /) -> Held:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        return Unreadable(str(error))


def parsed(held: Held, /) -> Json | Unreadable | None:
    if not isinstance(held, bytes):
        return held
    try:
        data: Json = json.loads(held.decode().replace("\r\n", "\n"))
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


def encoded(data: Json, /) -> bytes:
    return json.dumps(data, indent=1).encode()


def write(path: Path, data: Json, /) -> None:
    write_bytes(path, encoded(data))


def _temporary(path: Path, data: bytes, /) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(
        prefix=f"{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
    except BaseException:
        Path(name).unlink()
        raise
    return Path(name)


def write_bytes(path: Path, data: bytes, /, tries: float = TRIES) -> None:
    temporary = _temporary(path, data)
    try:
        _patiently(partial(os.replace, temporary, path), tries)
    except BaseException:
        temporary.unlink()
        raise


def keep(path: Path, held: bytes | Unreadable, beside: Path, /) -> None:
    """Gives what path holds the name beside too, with a link, which needs no read and
    no room. A disk with no links gets a copy of what was read, and a file that no one
    can read moves there. One held against a swap refuses the move to its own name, and
    then only a copy of what was read is made."""
    try:
        os.replace(path, path)
        os.link(path, beside)
    except OSError:
        if isinstance(held, Unreadable):
            os.replace(path, beside)
        else:
            write_bytes(beside, held, tries=1)


def rewrite[T](
    path: Path,
    made: Callable[[Held], tuple[bytes, T]],
    kept: Callable[[Held], None],
    /,
) -> T:
    """Writes over path the bytes made gives for what path holds, and gives back what
    came with them. Each try reads path, has kept save what must not be lost, and swaps.
    The last two come only right after a read that gives the same. A folder that takes
    no new file fails with no wait."""
    temporaries: list[Path] = []
    changed = f"{path.name} changed as it was saved"

    @cache
    def ready(held: Held) -> tuple[Path, T]:
        data, result = made(held)
        temporaries.append(_temporary(path, data))
        return temporaries[-1], result

    def unchanged(held: Held) -> None:
        if contents(path) != held:
            raise PermissionError(changed)

    def swap() -> T:
        held = contents(path)
        temporary, result = ready(held)
        unchanged(held)
        try:
            kept(held)
        except FileNotFoundError as gone:
            raise PermissionError(changed) from gone
        unchanged(held)
        os.replace(temporary, path)
        return result

    try:
        ready(contents(path))
        return _patiently(swap, TRIES)
    finally:
        for each in temporaries:
            with suppress(OSError):
                each.unlink()
