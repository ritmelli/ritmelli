"""The journal: diagnostics.jsonl, a line of JSON per record, written by a thread of its
own, so who tells a record never waits for the disk. The file goes on from one run to
the next. Each run, and each new file, begins with the start line of the run."""

import contextlib
import itertools
import json
import os
import re
import sys
import threading
import time
from collections.abc import Callable, Mapping
from io import FileIO
from pathlib import Path
from queue import Empty, SimpleQueue

from ritmelli.diagnostics.calls import Record, stamped

FILE = "diagnostics.jsonl"
MOST_BYTES = 2 << 20
MOST_WAITING = 5000
SLICE = 20
PAUSE_S = 0.002
PULSE_S = 60.0
LAST_WORDS_S = 1.0

type Told = Record | Callable[[], Record]


def cause_of(file: Path, /) -> str | None:
    """How the last run of the file ended. None when it did not say, as one that was
    killed, or when the file cannot be read."""
    edges = rb'{"kind": "(?:start"|end".*"cause": "(\w+)")'
    try:
        causes: list[bytes] = [b"", *re.findall(edges, file.read_bytes())]
    except OSError:
        return None
    return causes[-1].decode() or None


class Journal:
    """A line past MOST_BYTES goes to a new file, and the full one stays as the only
    copy. A record that cannot be made into a line of JSON, or that finds MOST_WAITING
    before it, is lost and counted."""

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
        self._open = True
        self._door = threading.RLock()
        self._due = time.monotonic() + PULSE_S
        self._thread = threading.Thread(target=self._run, name="journal", daemon=True)
        self._thread.start()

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
        with self._door:
            self._open = False
            self._waiting.put(lambda: {**told, "lost": next(self._lost)})
            self._waiting.put(None)
        self._thread.join(LAST_WORDS_S)

    def _run(self) -> None:
        file = self._append(self._opened(), b"")
        for count, told in enumerate(iter(self._next, None)):
            try:
                record = told() if callable(told) else told
                line = f"{json.dumps(record, default=float)}\n".encode()
            except Exception:
                next(self._lost)
            else:
                file = self._append(file, line)
            if not count % SLICE:
                time.sleep(PAUSE_S)
        file.close()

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
        os.utime(self._path)

    def _append(self, file: FileIO, line: bytes, /) -> FileIO:
        """The file that took the line, a new one when the line did not fit."""
        if file.tell() + len(self._first + line) > MOST_BYTES:
            file.close()
            self._path.replace(f"{self._path}.previous")
            file = self._opened()
        file.write(self._first + line)
        self._first = b""
        return file

    def _opened(self) -> FileIO:
        """A line that a power cut left in half ends here, apart from the next one."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        file = FileIO(self._path, "a+")
        if size := file.tell():
            file.seek(size - 1)
            if file.read() != b"\n":
                file.write(b"\n")
        else:
            self._first = self._start
        return file
