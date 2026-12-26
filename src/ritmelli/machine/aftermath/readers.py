"""A reader tells the journal what a process left behind that is not in it, such as the
error in the state of the update task or the Windows event of a native crash. It is a
function in a file of this folder, and `start` finds it there."""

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


class Opening(NamedTuple):
    """The folder of the app that is open, the one of its journal, and what is set once
    it closes."""

    app: Path
    logs: Path
    stopped: Event


class Stopped(BaseException):
    """The app closes in the middle of a file or of a log of Windows, so what was read
    of it is not all. No reader takes it for an error of its own."""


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


def lines(file: Path, stopped: Event, /) -> Iterator[bytes]:
    """The lines of a file of any size, with a pause after each SLICE of them, so the
    sound goes on. One past LONGEST comes in pieces."""
    with file.open("rb") as opened:
        pieces = iter(partial(opened.readline, LONGEST), b"")
        for count, line in enumerate(pieces, 1):
            yield line
            if not count % SLICE and stopped.wait(PAUSE_S):
                raise Stopped
