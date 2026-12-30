"""The deletions of audio files that began. One that its run did not end, since the app
closed or something held the file, ends at a later start. Until it ends, <name>.deleted
beside the file holds the date that the file got as its record left the shelf."""

import os
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

from ritmelli.storage import disk

SUFFIX = ".deleted"


def _beside(audio: Path, /) -> Path:
    return audio.with_name(f"{audio.name}{SUFFIX}")


def begin(audio: Path, /) -> None:
    """The file gets the date of now, which a copy of it from a backup does not have. If
    the disk refuses, only this run can end the deletion."""
    with suppress(OSError):
        os.utime(audio)
        disk.write(_beside(audio), audio.stat().st_mtime_ns)


def end(audio: Path, /) -> None:
    with suppress(OSError):
        _beside(audio).unlink()


def replaced(audio: Path, /) -> bool:
    """A file of another date is not the one that was deleted."""
    date = disk.read(_beside(audio))
    return isinstance(date, int) and audio.exists() and audio.stat().st_mtime_ns != date


def left(library: Path, /) -> Iterator[Path]:
    """The files still to delete, also one that is gone already."""
    for each in library.glob(f"*{SUFFIX}"):
        if isinstance(disk.read(each), int):
            yield each.with_suffix("")
