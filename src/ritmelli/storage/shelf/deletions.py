"""The deletions of audio files that began. One that waits for the sound ends as the app
closes. One that its run did not end, since the app was killed or something held the
file, ends at a later start. Until it ends, <name>.deleted beside the file holds the
date that the file got as its record left the shelf. One with other content is not of
the app, which leaves it as it is."""

import json
import os
from collections.abc import Iterable, Iterator
from contextlib import suppress
from datetime import datetime
from pathlib import Path

from ritmelli.storage import disk

SUFFIX = ".deleted"
IN_2001 = datetime.fromisoformat("2001-02-03T04:05:06Z").timestamp()


def _beside(audio: Path, /) -> Path:
    return audio.with_name(f"{audio.name}{SUFFIX}")


def _date(audio: Path, /) -> int | None:
    """None without a <name>.deleted of the app. It raises when that cannot be read."""
    data = None
    with suppress(FileNotFoundError, ValueError):
        data = json.loads(_beside(audio).read_bytes())
    match data:
        case {"deleted": int(date), **more} if not (more or isinstance(date, bool)):
            pass
        case _:
            date = None
    return date


def begin(audio: Path, /) -> int | None:
    """The file gets the date of now, which a copy of it from a backup does not have,
    and this returns it, or None if the disk refuses it. Then only this run can end the
    deletion. So too when <name>.deleted cannot be written, unless resume writes it."""
    try:
        os.utime(audio)
        date = audio.stat().st_mtime_ns
    except OSError:
        return None
    with suppress(OSError):
        if _date(audio) is not None or not _beside(audio).exists():
            disk.write(_beside(audio), {"deleted": date})
    return date


def end(audio: Path, /) -> None:
    if _date(audio) is not None:
        _beside(audio).unlink()


def cancel(audio: Path, /) -> None:
    """Neither the closing nor a later start ends the deletion. While another program
    holds <name>.deleted, the file gets a date that no delete wrote in there. If the
    disk refuses that too, one of them still deletes the file."""
    try:
        end(audio)
    except OSError:
        with suppress(OSError):
            os.utime(audio, (IN_2001, IN_2001))


def resume(audio: Path, date: int | None, /) -> None:
    """The closing or a later start ends the deletion if the file still has its date."""
    if audio.stat().st_mtime_ns == date and not _beside(audio).exists():
        disk.write(_beside(audio), {"deleted": date})


def replaced(audio: Path, date: int | None, /) -> bool:
    """A file of another date is not the one that was deleted."""
    return date is not None and audio.exists() and audio.stat().st_mtime_ns != date


def named(library: Path, /) -> Iterator[Path]:
    """The files with a <name>.deleted, also one that is not of the app. A folder
    that cannot be listed gives none, and no error tells it."""
    with suppress(OSError):
        for each in library.glob(f"*{SUFFIX}"):
            yield each.with_suffix("")


def left(audios: Iterable[Path], /) -> Iterator[tuple[Path, int]]:
    """Those still to delete, also one that is gone already, each with its date."""
    for audio in audios:
        with suppress(OSError):
            if (date := _date(audio)) is not None:
                yield audio, date
