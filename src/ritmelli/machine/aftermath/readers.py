"""A reader tells the journal what a process with no journal of its own left behind,
such as the error in the state of the update task. It is a function in a file of this
folder, and `start` finds it there."""

import contextlib
import hashlib
import os
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from threading import Event
from typing import BinaryIO, NamedTuple

from ritmelli.kernel import Constant
from ritmelli.kernel.codec import Json

SLICE = Constant(200, "lines", why="Python works on them for less than 1 ms.")
PAUSE_S = Constant(0.002, "s", why="The thread of the sound takes its turn in it.")
LONGEST = 64 << 10
MOST_BYTES = 256 << 10
BLOCK = Constant(16 << 10, "bytes", why="A reader searches it in less than 1 ms.")


class Opening(NamedTuple):
    """The folder of the app that is open, and what is set once it closes."""

    app: Path
    stopped: Event


class Stopped(BaseException):
    """The app closes during a read, whose bookmark would not be kept. No reader takes
    it for an error of its own."""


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


def follow(
    file: Path,
    copy: Path,
    bookmark: Json,
    stopped: Event,
    tell: Callable[[bytes], object],
    /,
) -> Json:
    """Tells what a log got since the bookmark, some whole lines at a time with a pause
    after each BLOCK, and gives the new one: which file it is and a place in it, or
    nothing when no log is there. A log that grew too long is renamed to the copy, over
    the last one, and starts again as another file. Windows renames and replaces no file
    that is open here, so with the log open before the copy neither changes in the
    middle. A line with no end yet waits for the next read. With no bookmark, or a
    damaged one, only what comes from now on is told. A log shorter than its place was
    emptied, and is told whole. The memory holds a whole line, so each must be short."""
    match bookmark:
        case []:
            places = dict[int, int]()
        case [int(known), int(place)] if place >= 0:
            places = {known: place}
        case _:
            places = None
    logs = list[tuple[int, BinaryIO]]()
    kept: Json = []
    with contextlib.ExitStack() as held:
        for each in (file, copy):
            with contextlib.suppress(FileNotFoundError):
                opened = held.enter_context(each.open("rb"))
                inode = os.fstat(opened.fileno()).st_ino
                logs.insert(0, (inode, opened))
                if places and inode in places:
                    break
        for inode, opened in logs:
            size = opened.seek(0, os.SEEK_END)
            at = size if places is None else places.get(inode, 0)
            at = opened.seek(at if at <= size else 0)
            unfinished = b""
            for block in iter(partial(opened.read, int(BLOCK)), b""):
                whole, end, unfinished = (unfinished + block).rpartition(b"\n")
                if end:
                    tell(whole + end)
                    at += len(whole) + 1
                if len(block) == BLOCK and stopped.wait(PAUSE_S):
                    raise Stopped
            kept = [inode, at]
    if stopped.is_set():
        raise Stopped
    return kept
