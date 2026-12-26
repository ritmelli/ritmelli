"""A reader tells the journal what a process with no journal of its own left behind,
such as the error in the state of the update task. It is a function in a file of this
folder, and `start` finds it there."""

import hashlib
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from threading import Event
from typing import NamedTuple

from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json

SLICE = Constant(200, "lines", why="Python works on them for less than 1 ms.")
PAUSE_S = Constant(0.002, "s", why="The thread of the sound takes its turn in it.")
LONGEST = 64 << 10
MOST_BYTES = 256 << 10


class Opening(NamedTuple):
    """The folder of the app that is open, and what is set once it closes."""

    app: Path
    stopped: Event


class Stopped(BaseException):
    """The app closes in the middle of a file, so what was read of it is not all. No
    reader takes it for an error of its own."""


Reader = Callable[[Opening, Json], Json]

readers: dict[str, Reader] = {}


def reads(name: str, /) -> Callable[[Reader], None]:
    """The reader gets the bookmark it gave the last time, also before the app opened
    again, or None, and gives the new one: a place, a time or a digest, and never a text
    of what it read. With None, a log can hold failures of months ago, and a file with
    only the last state holds the one of now."""

    def keep(reader: Reader) -> None:
        readers[name] = reader

    return keep


def changed(file: Path, bookmark: Json, /) -> tuple[str, bytes] | None:
    """The digest and all of a file that holds only the last state. None when it is not
    there, or when the bookmark is its digest. One past MOST_BYTES is damaged."""
    try:
        with file.open("rb") as opened:
            told = opened.read(MOST_BYTES + 1)
    except FileNotFoundError:
        return None
    if len(told) > MOST_BYTES:
        raise ValueError
    digest = hashlib.sha256(told).hexdigest()
    return None if digest == bookmark else (digest, told)


def lines(file: Path, stopped: Event, place: int = 0, /) -> Iterator[bytes]:
    """The lines of a file from a place on, with a pause for the sound after each SLICE.
    One past LONGEST comes in pieces, and one that has no end yet is left out."""
    with file.open("rb") as opened:
        opened.seek(place)
        pieces = iter(partial(opened.readline, LONGEST), b"")
        for count, line in enumerate(pieces, 1):
            if len(line) < LONGEST and not line.endswith(b"\n"):
                return
            yield line
            if not count % SLICE and stopped.wait(PAUSE_S):
                raise Stopped
