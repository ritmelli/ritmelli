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
from collections.abc import Callable, Generator, Mapping
from io import FileIO
from pathlib import Path
from queue import Empty, SimpleQueue

from ritmelli.diagnostics import calls
from ritmelli.diagnostics.calls import Record, stamped

FILE = "diagnostics.jsonl"
MOST_BYTES = 2 << 20
SLACK_BYTES = 256 << 10
MOST_WAITING = 5000
SLICE = 20
PAUSE_S = 0.002
PULSE_S = 60.0
LAST_WORDS_S = 1.0

type Told = Record | Callable[[], Record]


def cause_of(file: Path, /) -> str | None:
    """How the run before this one ended. None when it did not say, as one that was
    killed, or when the file cannot be read. One that left no line, nor took the line
    end off the last one as _mark_refused does, gives how an older run ended."""
    edges = rb'{"kind": "(?:start"|end".*"cause": "(\w+)".*\n)'
    try:
        causes: list[bytes] = [b"", *re.findall(edges, file.read_bytes())]
    except OSError:
        return None
    return causes[-1].decode() or None


class Journal:
    """A line past MOST_BYTES goes to a new file, and the full one stays as the only
    copy. While another program keeps the full one from going aside, it takes up to
    SLACK_BYTES more. A record that cannot be made into a line of JSON, that finds
    MOST_WAITING before it or that the disk refuses is lost and counted. After a
    refusal the disk gets another try each PULSE_S, and one more as the run ends."""

    def __init__(self, logs: Path, build: Mapping[str, str], /) -> None:
        self._path = logs / FILE
        windows = None
        if sys.platform == "win32":
            windows = ".".join(map(str, sys.getwindowsversion().platform_version))
        given = {"opens": False, **build, "windows": windows, "pid": os.getpid()}
        start = stamped({**given, "previous": cause_of(self._path)})
        self._start = f"{json.dumps({'kind': 'start', **start})}\n".encode()
        self._first = self._start
        self._waiting = SimpleQueue[Told | None]()
        self._lost = itertools.count()
        self._file: FileIO | None = None
        self._refused = self._said = False
        self._open = True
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

    def end(self, cause: str, /) -> None:
        """Nothing enters after it: a late record is lost, and the end line counts it if
        that line still waits. Waits for the disk, but only up to LAST_WORDS_S."""
        told = {"kind": "end", **stamped({"opens": False, "cause": cause})}

        def last() -> Record:
            self._pulse()
            return {**told, "lost": next(self._lost)}

        with self._door:
            self._open = False
            self._waiting.put(last)
            self._waiting.put(None)
        self.writer.join(LAST_WORDS_S)

    def _run(self) -> None:
        self._write(b"")
        for count, told in enumerate(iter(self._next, None)):
            try:
                record = told() if callable(told) else told
                line = f"{json.dumps(record, default=float)}\n".encode()
            except Exception:
                next(self._lost)
            else:
                self._write(line)
            if not count % SLICE:
                time.sleep(PAUSE_S)
        self._close()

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
        run. It loses its line end, which takes no room, so cause_of leaves it out. A
        file that refuses that too keeps it."""
        with contextlib.suppress(OSError):
            if self._first and (told := self._path.read_bytes()).endswith(b"\n"):
                os.truncate(self._path, len(told) - 1)

    def _append(self, line: bytes, /) -> None:
        """A line the disk takes only in part is taken back whole."""
        file = self._file or self._opened()
        size = file.tell() + len(self._first + line)
        if size > MOST_BYTES:
            self._close()
            try:
                self._path.replace(f"{self._path}.previous")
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


@contextlib.contextmanager
def journal(logs: Path, build: Mapping[str, str], /) -> Generator[threading.Thread]:
    """While it is open, every record of this process goes to the journal in logs. Gives
    the thread that writes them, which can go on after the end."""
    made = Journal(logs, build)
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
