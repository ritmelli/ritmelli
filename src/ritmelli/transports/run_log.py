"""run.log and run.err: what the app prints when it has no console, for a person. A
thread writes each one, so a print never waits for the disk and never raises."""

import atexit
import io
import logging
import os
import sys
import threading
from contextlib import closing, suppress
from datetime import datetime
from pathlib import Path
from queue import SimpleQueue
from time import monotonic
from typing import TextIO, cast, override

MOST_BYTES = 1 << 20
SLACK_BYTES = 1 << 18
RETRY_SECONDS = 60.0
CLOSE_SECONDS = 1.0


class Capped:
    """A file that goes aside and starts again before a line takes it past MOST_BYTES.
    While another program keeps it from going aside, it takes up to SLACK_BYTES more and
    then loses lines, and it tries again with the first line after RETRY_SECONDS. A line
    the disk takes only in part is taken back whole."""

    def __init__(self, path: Path, /) -> None:
        self._path = path
        self._file: io.FileIO | None = None
        self._turn_at = 0.0

    def append(self, line: bytes, /) -> None:
        file = self._file
        if (
            file is None
            or file.closed
            or (file.tell() + len(line) > MOST_BYTES and monotonic() >= self._turn_at)
        ):
            file = self._file = self._turned()
        begun_at = file.tell()
        if begun_at + len(line) <= MOST_BYTES + SLACK_BYTES:
            written = file.write(line)
            if written < len(line):
                file.seek(file.truncate(begun_at))

    def _turned(self) -> io.FileIO:
        self.close()
        aside = self._path.with_name(f"{self._path.stem}.previous{self._path.suffix}")
        with suppress(OSError):
            self._path.replace(aside)
        file = self._path.open("ab", buffering=0)
        if file.tell():
            self._turn_at = monotonic() + RETRY_SECONDS
        return file

    def close(self) -> None:
        if self._file is not None:
            self._file.close()


class Begun(threading.local):
    text = ""


class Dated(io.TextIOBase):
    """A stream whose lines each begin with the local time. A line goes to the file once
    its thread ends it, so the lines of two threads never mix. An empty text goes first,
    so the file goes aside as the app opens, also in a run that prints nothing to it."""

    def __init__(self, path: Path, /) -> None:
        self._begun = Begun()
        self._lines: SimpleQueue[str | None] = SimpleQueue()
        self._lines.put("")
        self._thread = threading.Thread(
            target=self._drain, args=(path,), name="run-log", daemon=True
        )
        self._thread.start()

    @override
    def write(self, text: str, /) -> int:
        *lines, self._begun.text = (self._begun.text + text).split("\n")
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        for line in lines:
            self._lines.put(f"{now} {line}{os.linesep}")
        return len(text)

    @override
    def close(self) -> None:
        self._lines.put(None)
        self._thread.join(CLOSE_SECONDS)

    def _drain(self, path: Path, /) -> None:
        with closing(Capped(path)) as file:
            while (line := self._lines.get()) is not None:
                with suppress(OSError):
                    file.append(line.encode("utf-8", "backslashreplace"))


def logged(logs: Path, /) -> None:
    logs.mkdir(parents=True, exist_ok=True)
    for name, stream in (("run.log", "stdout"), ("run.err", "stderr")):
        dated = Dated(logs / name)
        atexit.register(dated.close)
        setattr(sys, stream, dated)
    for handler in logging.getLogger("pywebview").handlers:
        cast(logging.StreamHandler[TextIO], handler).setStream(sys.stderr)
