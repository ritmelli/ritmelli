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
MOST_BYTES = Constant(
    64 * 1024,
    "bytes",
    why="With MOST_WAITING and MOST_SENT, the folder stays under 3 MB.",
)
LAST_STEPS = Constant(
    10,
    "steps",
    why="What a report past MOST_BYTES keeps: the steps right before an error say the"
    " most about it.",
)


def fitted(report: dict[str, Json], /) -> bytes | None:
    data, steps = json.dumps(report).encode(), report.get("steps")
    if len(data) > MOST_BYTES and isinstance(steps, list):
        data = json.dumps({**report, "steps": steps[-int(LAST_STEPS) :]}).encode()
    return data if len(data) <= MOST_BYTES else None


def oldest_first(folder: Path, /) -> list[tuple[float, Path]]:
    with suppress(OSError):
        return sorted((path.stat().st_mtime, path) for path in folder.glob("*.json"))
    return []


class Spool:
    def __init__(self, folder: Path, /) -> None:
        self._waiting = folder / "waiting"
        self._sent = folder / "sent"
        self._left: set[str] = set()
        self._lock = Lock()

    def put(self, report: dict[str, Json], /) -> bool:
        data = fitted(report)
        path = self._waiting / f"{report['id']}.json"
        with self._lock:
            kept = self._kept()
            automatic = [n for n, each in kept.items() if not each.get("by_person")]
            over = len(kept) + 1 - int(MOST_WAITING)
            if data is None or (over > 0 and not automatic):
                return False
            files = oldest_first(self._waiting)
            after = [math.nextafter(at, math.inf) for at, _ in files]
            now = max([time.time(), *after])
            try:
                disk.write_bytes(path, data)
                os.utime(path, (now, now))
            except OSError:
                return False
            for name in automatic[: max(0, over)]:
                self._leave(name)
            return True

    def waiting(self) -> list[dict[str, Json]]:
        with self._lock:
            return [*self._kept().values()]

    def sent(self, name: str, at: float, /) -> None:
        path, copy = self._waiting / f"{name}.json", self._sent / f"{name}.json"
        with self._lock:
            with suppress(OSError):
                self._sent.mkdir(exist_ok=True)
                try:
                    path.replace(copy)
                except PermissionError:
                    disk.write_bytes(copy, path.read_bytes())
                os.utime(copy, (at, at))
                others = [each for _, each in oldest_first(self._sent) if each != copy]
                for old in others[: 1 - int(MOST_SENT)]:
                    old.unlink()
            self._leave(name)

    def drop(self, name: str, /) -> None:
        with self._lock:
            self._leave(name)

    def clear(self) -> None:
        with self._lock:
            for name, report in self._kept().items():
                if report.get("installation") is not None:
                    self._leave(name)

    def _kept(self) -> dict[str, dict[str, Json]]:
        kept: dict[str, dict[str, Json]] = {}
        for _, path in oldest_first(self._waiting):
            report: Json = None
            with suppress(OSError):
                with suppress(ValueError):
                    report = json.loads(path.read_bytes())
                if isinstance(report, dict) and path.stem not in self._left:
                    kept[path.stem] = report
                else:
                    self._leave(path.stem)
        return kept

    def _leave(self, name: str, /) -> None:
        self._left.add(name)
        with suppress(OSError):
            (self._waiting / f"{name}.json").unlink()
