import json
import math
import os
import time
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


def fitted(report: dict[str, Json], /) -> bytes | None:
    data, steps = json.dumps(report).encode(), report.get("steps")
    if len(data) > MOST_BYTES and isinstance(steps, list):
        data = json.dumps({**report, "steps": steps[-int(LAST_STEPS) :]}).encode()
    return data if len(data) <= MOST_BYTES else None


def json_files(folder: Path, /) -> list[Path]:
    with suppress(FileNotFoundError):
        return [path for path in folder.iterdir() if path.suffix == ".json"]
    return []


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
    def __init__(self, folder: Path, /) -> None:
        self._waiting = folder / "waiting"
        self._sent = folder / "sent"
        self._left: set[str] = set()
        self._lock = Lock()

    def put(self, report: dict[str, Json], /) -> bool:
        data = fitted(report)
        if data is None:
            return False
        path = self._waiting / f"{report['id']}.json"
        with self._lock:
            try:
                timed = oldest_first(json_files(self._waiting))
                over, leaving = self._past_the_most(self._read(timed), 1)
                if len(leaving) < over:
                    return False
                disk.write_bytes(path, data)
            except OSError:
                return False
            after = [math.nextafter(at, math.inf) for at, _ in timed]
            now = max([time.time(), *after])
            with suppress(OSError):
                os.utime(path, (now, now))
            for name in leaving:
                self._leave(name)
            return True

    def waiting(self) -> list[dict[str, Json]]:
        with self._lock, suppress(OSError):
            return [*self._kept().values()]
        return []

    def sent(self, name: str, at: float, /) -> None:
        path = self._waiting / f"{name}.json"
        with self._lock:
            with suppress(OSError):
                self._sent.mkdir(exist_ok=True)
                copies = in_the_order_they_left(json_files(self._sent))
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
                    with suppress(OSError):
                        old.unlink()
            self._leave(name)

    def drop(self, name: str, /) -> None:
        with self._lock:
            self._leave(name)

    def clear(self) -> None:
        with self._lock, suppress(OSError):
            for name, report in self._kept().items():
                if report.get("installation") is not None:
                    self._leave(name)

    def _kept(self) -> dict[str, dict[str, Json]]:
        read = self._read(oldest_first(json_files(self._waiting)))
        for name in self._past_the_most(read, 0)[1]:
            self._leave(name)
        return {name: each for name, each in read.items() if name not in self._left}

    def _read(self, timed: list[tuple[float, Path]], /) -> dict[str, dict[str, Json]]:
        read: dict[str, dict[str, Json]] = {}
        for _, path in timed:
            report: Json = None
            with suppress(OSError):
                with suppress(ValueError):
                    report = json.loads(path.read_bytes())
                if not isinstance(report, dict) or report.get("id") != path.stem:
                    report = {}
                    self._left.add(path.stem)
                read[path.stem] = report
                if path.stem in self._left:
                    self._leave(path.stem)
        return read

    def _past_the_most(
        self, read: dict[str, dict[str, Json]], new: int, /
    ) -> tuple[int, list[str]]:
        there = {path.stem for path in json_files(self._waiting)}
        copied: set[str] = set()
        with suppress(OSError):
            copies = in_the_order_they_left(json_files(self._sent))
            copied = {name for _, name, _ in copies}
        already_left = self._left | copied
        automatic = {name for name in read if not read[name].get("by_person")}
        allowed = there & (copied | automatic)
        may_go = [name for name in read if name in allowed]
        may_go.sort(key=lambda name: name not in already_left)
        over = max(0, len(there) + new - int(MOST_WAITING))
        return over, may_go[:over]

    def _leave(self, name: str, /) -> None:
        self._left.add(name)
        with suppress(OSError):
            (self._waiting / f"{name}.json").unlink()
