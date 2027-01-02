import json
import math
import os
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from pathlib import Path
from threading import Lock

from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json
from ritmelli.storage import disk

MOST_WAITING = Constant(20, "reports", why="Days with no network fit, and no more.")
MOST_SENT = Constant(20, "reports", why="As many as can wait, for a person to read.")
MOST_BYTES = Constant(64 * 1024, "bytes", why="Both folders stay under 3 MB.")
LAST_STEPS = Constant(10, "steps", why="The steps right before an error say the most.")
PAUSE = Constant(0.001, "s", why="The sound runs between two pieces of work.")

type MayWait = Callable[[dict[str, Json]], bool]


def fitted(report: dict[str, Json], /) -> bytes | None:
    data, steps = json.dumps(report).encode(), report.get("steps")
    if len(data) > MOST_BYTES and isinstance(steps, list):
        data = json.dumps({**report, "steps": steps[-int(LAST_STEPS) :]}).encode()
    return data if len(data) <= MOST_BYTES else None


def files_in(folder: Path, /) -> list[Path]:
    with suppress(FileNotFoundError):
        return [*folder.iterdir()]
    return []


def unlinked(path: Path, /) -> bool:
    try:
        path.unlink()
    except OSError:
        return False
    return True


def oldest_first(files: list[Path], /) -> list[tuple[float, Path]]:
    timed: list[tuple[float, Path]] = []
    for path in files:
        with suppress(OSError):
            timed.append((path.stat().st_mtime, path))
    return sorted(timed)


def in_the_order_they_left(copies: list[Path], /) -> list[tuple[int, str, Path]]:
    numbered: list[tuple[int, str, Path]] = []
    for path in copies:
        number, _, name = path.stem.partition("-")
        with suppress(ValueError):
            numbered.append((int(number), name, path))
    return sorted(numbered)


class Spool:
    def __init__(self, folder: Path, may_wait: MayWait = lambda _: True, /) -> None:
        self._waiting = folder / "waiting"
        self._sent = folder / "sent"
        self._may_wait = may_wait
        self._left: set[str] = set()
        self._lock = Lock()

    def put(self, report: dict[str, Json], /) -> bool:
        """Asks may_wait before another report loses its place to this one, and again
        right before the file is there. A no that comes later takes the file: its clear
        waits for this turn to end."""
        data = fitted(report)
        if data is None:
            return False
        path = self._waiting / f"{report['id']}.json"

        def made() -> bytes:
            if not self._may_wait(report):
                raise OSError
            return data

        with self._lock:
            try:
                kept = [n for n, each in self._kept() if not each.get("by_person")]
                files = files_in(self._waiting)
                timed = oldest_first(files)
                over = len(files) + 1 - int(MOST_WAITING)
                if not (self._may_wait(report) and self._makes_room(kept, over)):
                    return False
                disk.rewrite(path, made, math.inf)
            except OSError:
                return False
            after = [math.nextafter(at, math.inf) for at, _ in timed]
            now = max([time.time(), *after])
            with suppress(OSError):
                os.utime(path, (now, now))
            return True

    def waiting(self) -> list[dict[str, Json]]:
        with self._lock, suppress(OSError):
            return [report for _, report in self._kept()]
        return []

    def sent(self, name: str, at: float, /) -> None:
        path = self._waiting / f"{name}.json"
        with self._lock:
            with suppress(OSError):
                self._sent.mkdir(exist_ok=True)
                copies = in_the_order_they_left(files_in(self._sent))
                number = copies[-1][0] + 1 if copies else 1
                copy = self._sent / f"{number}-{name}.json"
                try:
                    path.replace(copy)
                except PermissionError:
                    disk.write_bytes(copy, path.read_bytes())
                with suppress(OSError):
                    os.utime(copy, (at, at))
                same = [old for _, each, old in copies if each == name]
                others = [old for _, each, old in copies if each != name]
                for old in [*same, *others[: 1 - int(MOST_SENT)]]:
                    unlinked(old)
            self._leave(name)

    def drop(self, name: str, /) -> None:
        with self._lock:
            self._leave(name)

    def clear(self) -> None:
        with self._lock, suppress(OSError):
            for name, report in self._kept():
                if report.get("installation") is not None:
                    self._leave(name)

    def _kept(self) -> Iterator[tuple[str, dict[str, Json]]]:
        files = files_in(self._waiting)
        for path in files:
            if path.suffix == ".tmp" or path.stem in self._left:
                unlinked(path)
        reports = [path for path in files if path.suffix == ".json"]
        for _, path in oldest_first(reports):
            report: Json = None
            with suppress(OSError):
                with suppress(ValueError):
                    report = json.loads(path.read_bytes())
                if not isinstance(report, dict) or report.get("id") != path.stem:
                    self._leave(path.stem)
                elif path.stem not in self._left:
                    yield path.stem, report
            time.sleep(PAUSE)

    def _makes_room(self, automatic: list[str], over: int, /) -> bool:
        if len(automatic) < over:
            return False
        for name in automatic:
            if over > 0 and unlinked(self._waiting / f"{name}.json"):
                over -= 1
        return over <= 0

    def _leave(self, name: str, /) -> None:
        self._left.add(name)
        unlinked(self._waiting / f"{name}.json")
