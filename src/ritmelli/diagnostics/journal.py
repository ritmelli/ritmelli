"""The journal: diagnostics.jsonl, a line of JSON per record, written by a thread of its
own, so who tells a record never waits for the disk. The file goes on from one run to
the next. Each run, and each new file, begins with the start line of the run."""

import contextlib
import errno
import itertools
import json
import os
import re
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Generator, Iterable, Iterator, Mapping
from io import FileIO
from pathlib import Path
from queue import Empty, SimpleQueue
from typing import LiteralString, NamedTuple

from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls import Record, stamped

FILE = "diagnostics.jsonl"
COPY = f"{FILE}.previous"
MOST_BYTES = 2 << 20
SLACK_BYTES = 256 << 10
MOST_WAITING = 5000
SLICE = 20
PAUSE_S = 0.002
PULSE_S = 60.0
LAST_WORDS_S = 1.0
TAIL_BYTES = 64 << 10
MOST_OPENED = 5
MOST_CODES = 200
COUNTED = ("reason", "health", "stall", "child")

type Told = Record | Callable[[], Record | None]
type Listener = Callable[[Record], None]


class Previous(NamedTuple):
    """The run before this one. last_alive is the time of its file, at most PULSE_S
    older than its end while the disk takes that mark and no listener holds it up.
    cause is None when its file has none. last is what its last TAIL_BYTES hold, and
    opened its last MOST_OPENED that open a report, of those its file and copy have."""

    start: Record
    last_alive: float
    cause: str | None
    last: tuple[Record, ...]
    opened: tuple[Record, ...]


class Counted(NamedTuple):
    """How many times a record came in this run, with the numbers of the last one."""

    times: int
    numbers: dict[str, float]


def _records(lines: Iterable[bytes], /) -> Iterator[Record]:
    """A line that a power cut damaged is left out."""
    for line in lines:
        with contextlib.suppress(ValueError, RecursionError):
            if isinstance(record := json.loads(line), dict):
                yield record


def _marked(told: bytes, /) -> bool:
    """Whether a run that left no line came last: see _mark_refused."""
    return any(_records([told.rpartition(b"\n")[2]]))


def previous_of(file: Path, /) -> Previous | None:
    """None before the first run, when the file cannot be read, or after a run that left
    no line in it, even one whose earlier lines fill the copy. An older run with lines
    in the file still comes, with its own cause, when the last was killed before its
    first line, could not do what _mark_refused does, or lost all to a power cut, unless
    the older had closed and the cut left something, such as zeros, after its end line.
    A run that filled a file goes on in the next one, under the same start line."""
    try:
        with file.open("rb") as live:
            told, seen = live.read(), os.fstat(live.fileno())
    except OSError:
        return None
    first, _, rest = told[told.rfind(b'{"kind": "start"') :].partition(b"\n")
    start = next(_records([first]), None)
    gone = re.search(rb'{"kind": "end".*\n.', rest)
    if start is None or gone or _marked(told):
        return None
    with contextlib.suppress(OSError), file.with_name(COPY).open("rb") as full:
        _, same_run, older = full.read().rpartition(first)
        if same_run and not os.path.samestat(seen, os.fstat(full.fileno())):
            rest = older + b"\n" + rest
    last = tuple(_records(rest[-TAIL_BYTES:].splitlines()))
    lines = (each for each in reversed(rest.splitlines()) if b'"opens": true' in each)
    opened = itertools.islice(_records(lines), MOST_OPENED)
    cause = last[-1].get("cause") if last else None
    return Previous(start, seen.st_mtime, cause, last, tuple(opened)[::-1])


def windows() -> str | None:
    """The version of Windows, None on another system."""
    version = None
    if sys.platform == "win32":
        version = ".".join(map(str, sys.getwindowsversion().platform_version))
    return version


def _hand(listener: Listener, line: bytes, /) -> None:
    with contextlib.suppress(Exception):
        listener(json.loads(line))


class Journal:
    """A line past MOST_BYTES goes to a new file, and the full one stays as the only
    copy. While another program keeps the full one from going aside, it takes up to
    SLACK_BYTES more. A record that cannot be made into a line of JSON, that finds
    MOST_WAITING before it or that the disk refuses is lost and counted. After a
    refusal the disk gets another try each PULSE_S, and one more as the run ends. What
    the disk refuses still counts and still reaches the listeners. Only the thread of
    the journal touches them, so none of their code runs under the lock."""

    def __init__(self, logs: Path, build: Mapping[str, str], /) -> None:
        self._path = logs / FILE
        given = {"opens": False, **build, "windows": windows(), "pid": os.getpid()}
        self.previous = previous_of(self._path)
        start = stamped({**given, "previous": self.previous and self.previous.cause})
        self._start = f"{json.dumps({'kind': 'start', **start})}\n".encode()
        self._first = self._start
        self._waiting = SimpleQueue[Told | None]()
        self._lost = itertools.count()
        self._file: FileIO | None = None
        self._refused = self._said = False
        self._open = True
        self._latest = deque[bytes](maxlen=MOST_OPENED)
        self._listeners = list[Listener]()
        self._counted = dict[str, Counted]()
        self._door = threading.RLock()
        self._due = time.monotonic() + PULSE_S
        self.writer = threading.Thread(target=self._run, name="journal", daemon=True)
        self.writer.start()

    def put(self, told: Told, /) -> None:
        with self._door:
            if self._waiting.qsize() < MOST_WAITING and self._open:
                self._waiting.put(told)
            else:
                next(self._lost)

    def listen(self, listener: Listener, /) -> None:
        """A full queue leaves no listener out: it would miss the rest of the run."""

        def joins() -> None:
            for line in self._latest:
                _hand(listener, line)
            self._listeners.append(listener)

        self._waiting.put(joins)

    def counted(self) -> dict[str, Counted]:
        return {c: Counted(n, {**each}) for c, (n, each) in self._counted.items()}

    def ended(self, cause: str, /) -> None:
        """Only the first cause counts: nothing after it is read. A late record is lost,
        and the end line counts it if that line still waits."""
        told = {"kind": "end", **stamped({"opens": False, "cause": cause})}

        def last() -> Record:
            self._pulse()
            return {**told, "lost": next(self._lost)}

        with self._door:
            self._open = False
            self._waiting.put(last)
            self._waiting.put(None)

    def end(self, cause: str, /) -> None:
        """Waits for the disk, but only up to LAST_WORDS_S."""
        self.ended(cause)
        self.writer.join(LAST_WORDS_S)

    def _run(self) -> None:
        self._write(b"")
        for count, told in enumerate(iter(self._next, None)):
            try:
                record = told() if callable(told) else told
                if record is None:
                    continue
                line = f"{json.dumps(record, default=float)}\n".encode()
            except Exception:
                next(self._lost)
            else:
                self._write(line)
                with contextlib.suppress(Exception):
                    self._hear(record, line)
            if self._open and not count % SLICE:
                time.sleep(PAUSE_S)
        self._close()

    def _hear(self, record: Record, line: bytes, /) -> None:
        """counted reads from another thread, so what it reads never changes."""
        if record.get("opens"):
            self._latest.append(line)
            for listener in self._listeners:
                _hand(listener, line)
        elif record.get("kind") in COUNTED:
            code = record.get("code") or f"child.{record['process']}"
            times, _ = self._counted.get(code, (0, None))
            if times or len(self._counted) < MOST_CODES:
                now = Counted(times + 1, json.loads(line)["numbers"])
                self._counted = {**self._counted, code: now}

    def _next(self) -> Told | None:
        while True:
            left = self._due - time.monotonic()
            if left <= 0:
                self._pulse()
                continue
            with contextlib.suppress(Empty):
                return self._waiting.get(timeout=left)

    def _pulse(self) -> None:
        """The time of the file is the last sign of life of a run that gets killed."""
        self._due = time.monotonic() + PULSE_S
        self._refused = False
        self._write(b"")
        with contextlib.suppress(OSError):
            os.utime(self._path)

    def _write(self, line: bytes, /) -> None:
        if not self._refused:
            try:
                self._append(line)
            except OSError as error:
                self._refused = True
                self._close()
                self._mark_refused()
                if not self._said:
                    text = f"the journal leaves lines out: {error.strerror}"
                    with contextlib.suppress(Exception):
                        print(text, file=sys.stderr)
                self._said = True
        if line and self._refused:
            next(self._lost)

    def _mark_refused(self) -> None:
        """While no line of this run is in the file, the last one there is of an older
        run. It loses its line end, which takes no room, so previous_of leaves that run
        out. A line cut in half has none to lose, and goes. A file that refuses that too
        keeps both."""
        with contextlib.suppress(OSError):
            if self._first:
                told = self._path.read_bytes().removesuffix(b"\n")
                if not _marked(told):
                    told = told.rpartition(b"\n")[0]
                os.truncate(self._path, len(told))

    def _append(self, line: bytes, /) -> None:
        """A line the disk takes only in part is taken back whole."""
        file = self._file or self._opened()
        size = file.tell() + len(self._first + line)
        if size > MOST_BYTES:
            self._close()
            try:
                self._path.replace(self._path.with_name(COPY))
            except OSError:
                if size > MOST_BYTES + SLACK_BYTES:
                    raise
            file = self._opened()
        if whole := self._first + line:
            begun_at = file.tell()
            if file.write(whole) < len(whole):
                file.truncate(begun_at)
                raise OSError(errno.ENOSPC, "no room for a whole line")
            self._first, self._said = b"", False

    def _opened(self) -> FileIO:
        """A line that a power cut left in half ends here, apart from the next one."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        file = self._file = FileIO(self._path, "a+")
        if size := file.tell():
            file.seek(size - 1)
            if file.read() != b"\n":
                file.write(b"\n")
        else:
            self._first = self._start
        return file

    def _close(self) -> None:
        if self._file is not None:
            with contextlib.suppress(OSError):
                self._file.close()
        self._file = None


_running = list[Journal]()


def previous() -> Previous | None:
    """Read as the journal opened. None too while no journal is open."""
    return next((made.previous for made in _running), None)


def on_open(listener: Listener, /) -> None:
    """Calls listener with each record that opens a report, on the thread of the
    journal, and first with the last MOST_OPENED that came before, the oldest first.
    What it raises stops nothing, but no line is written while it waits."""
    for made in _running:
        made.listen(listener)


def counted() -> dict[str, Counted]:
    """The reason, health, stall and child records of this run that open no report, by
    code. A child has none and counts as child.<process>. A code past the first
    MOST_CODES is left out."""
    return next((made.counted() for made in _running), dict[str, Counted]())


def ended(cause: LiteralString, /) -> None:
    """Asks for the end line, for who knows the cause before the journal closes, and
    does not wait for the disk. What comes after it reaches neither the file, a listener
    nor counted."""
    for made in _running:
        made.ended(cause)


@contextlib.contextmanager
def journal(logs: Path, build: Mapping[str, str], /) -> Generator[threading.Thread]:
    """While it is open, every record of this process goes to the journal in logs. Gives
    the thread that writes them, which can go on after the end."""
    made = Journal(logs, build)
    _running.append(made)
    calls.record_with(made.put)
    cause = "closed"
    try:
        yield made.writer
    except Exception as error:
        cause = "fault"
        calls.fault(error, "main")
        raise
    finally:
        calls.record_with(None)
        made.end(cause)
        _running.clear()
