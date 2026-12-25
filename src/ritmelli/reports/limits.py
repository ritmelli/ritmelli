from collections.abc import Mapping
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Literal

from ritmelli.kernel import Constant
from ritmelli.kernel.codec import decode
from ritmelli.storage import disk

Who = Literal["app", "device", "person"]

DAY_ONE = datetime.min.replace(tzinfo=UTC)

AUTOMATIC = Constant(
    5,
    "reports a day",
    why="5 a day are 150 a month, so the 5,000 errors a month of the free plan of"
    " Sentry hold 33 PCs that reach the limit every day.",
)
FROM_DEVICES = Constant(
    2,
    "reports a day",
    why="Of the automatic ones, so the errors on the page of a phone, paired or not,"
    " never take the whole day of the PC.",
)
BY_PERSON = Constant(
    10,
    "reports a day",
    why="Counted apart, so the errors the app finds never keep a person from sending"
    " a report, and a person who tries again has room.",
)
KEYS = Constant(
    200, "keys", why="With no limit, an error that came once would stay for good."
)
SAVE_EVERY = Constant(
    60.0,
    "s",
    why="A save can wait for the disk, in the thread that writes the journal, so an"
    " error that repeats does not save each time.",
)
CAPS: tuple[tuple[tuple[Who, ...], Constant], ...] = (
    (("person",), BY_PERSON),
    (("device",), FROM_DEVICES),
    (("app", "device"), AUTOMATIC),
)


@dataclass
class Place:
    day: int
    who: Who


@dataclass
class Count:
    places: tuple[Place, ...]
    seen: int
    told: int

    def near(self, today: int) -> tuple[Place, ...]:
        return tuple(each for each in self.places if abs(each.day - today) <= 1)


@dataclass
class Saved:
    last: str | None
    keys: Mapping[str, Count]


class Limits:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = Lock()
        self._last: datetime | None = None
        self._keys: dict[str, Count] = {}
        self._tried = DAY_ONE
        self._unsaved = False
        data = disk.read(path)
        saved = decode(Saved, data) if isinstance(data, dict) else None
        if isinstance(saved, Saved):
            with suppress(ValueError):
                at = saved.last
                self._last = None if at is None else datetime.fromisoformat(at)
                self._keys = dict(saved.keys)

    @property
    def last(self) -> datetime | None:
        return self._last

    def take(self, key: str, now: datetime, who: Who, times: int) -> int | None:
        with self._lock:
            if who != "person":
                self._last = now
            today = (now - DAY_ONE).days
            count = self._keys.pop(key, Count((), 0, 0))
            self._keys[key] = count
            count.seen += times
            untold = count.seen - count.told
            used = any(each.day == today for each in count.places)
            leaves = not used and self._room(who, today)
            if leaves:
                count.places = (*count.near(today), Place(today, who))
                count.seen = count.told = untold
            if len(self._keys) > KEYS:
                idle = (k for k, each in self._keys.items() if not each.near(today))
                del self._keys[next(idle)]
            self._unsaved = True
            if leaves or abs(now - self._tried).total_seconds() >= SAVE_EVERY:
                self._tried = now
                self._save()
            return untold if leaves else None

    def give_back(self, key: str) -> None:
        with self._lock:
            count = self._keys[key]
            count.places, count.told = count.places[:-1], 0
            self._unsaved = True

    def close(self) -> None:
        with self._lock:
            if self._unsaved:
                self._save()

    def _room(self, who: Who, today: int) -> bool:
        places = [each for count in self._keys.values() for each in count.places]
        sent = [each.who for each in places if each.day == today]
        caps = [(group, cap) for group, cap in CAPS if who in group]
        return all(sum(each in group for each in sent) < cap for group, cap in caps)

    def _save(self) -> None:
        last = self._last and self._last.isoformat()
        with suppress(OSError):
            disk.write(self._path, asdict(Saved(last, self._keys)))
            self._unsaved = False
