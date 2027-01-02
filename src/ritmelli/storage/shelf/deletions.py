"""The deletions of audio files that began. One that its run did not end, since the app
closed or something held the file, ends at a later start. Until it ends, <name>.deleted
beside the file holds the date that the file got as its record left the shelf. One with
other content is not of the app, which leaves it as it is."""

import json
import os
from collections.abc import Iterable, Iterator
from contextlib import suppress
from datetime import datetime
from pathlib import Path

from ritmelli.storage import disk

SUFFIX = ".deleted"
UNDO = ".undo"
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


def _note(audio: Path, date: int, /) -> None:
    with suppress(OSError):
        if _date(audio) is not None or not _beside(audio).exists():
            disk.write(_beside(audio), {"deleted": date})


def begin(audio: Path, /) -> int | None:
    """The file gets the date of now, which a copy of it from a backup does not have,
    and this returns it, or None if the disk refuses it. Then only this run can end the
    deletion. So too when <name>.deleted cannot be written, unless resume writes it."""
    try:
        os.utime(audio)
        date = audio.stat().st_mtime_ns
    except OSError:
        return None
    _note(audio, date)
    return date


def end(audio: Path, /) -> None:
    if _date(audio) is not None:
        _beside(audio).unlink()


def cancel(audio: Path, /) -> None:
    """No later start ends the deletion, but of a file that waits for an undo, which no
    download takes. While another program holds <name>.deleted, the file gets a date
    that no delete wrote in there. If the disk refuses that too, a later start still
    deletes the file."""
    if audio.suffix == UNDO:
        return
    try:
        end(audio)
    except OSError:
        with suppress(OSError):
            os.utime(audio, (IN_2001, IN_2001))


def resume(audio: Path, date: int | None, /) -> None:
    """A later start ends the deletion again, if the file still has its date."""
    if audio.stat().st_mtime_ns == date and not _beside(audio).exists():
        disk.write(_beside(audio), {"deleted": date})


def replaced(audio: Path, date: int | None, /) -> bool:
    """A file of another date is not the one that was deleted."""
    return date is not None and audio.exists() and audio.stat().st_mtime_ns != date


def keep_for_undo(audio: Path, /) -> Path | None:
    """The file takes a name that no download gives, and this returns it. A later start
    that finds it there ends that, as EndUndo does. None leaves the file where it was:
    it is gone, the disk refuses, or the person has a file of that name or beside it, as
    <name>.deleted."""
    waits, kept = audio.with_name(f"{audio.name}{UNDO}"), None
    with suppress(OSError):
        date, before = audio.stat().st_mtime_ns, _date(waits)
        if not (waits.exists() if before is None else replaced(waits, before)):
            waits.unlink(missing_ok=True)
            _note(waits, date)
            if _date(waits) == date:
                kept = audio.replace(waits)
    return kept


def undo(waits: Path, /) -> None:
    """The file takes its own name again, unless a file is there, and this raises if the
    disk refuses. Its deletion goes on: a later start ends it, with the file only if the
    disk never had its record back."""
    audio = waits.with_suffix("")
    with suppress(FileNotFoundError):
        if not audio.exists():
            _note(audio, waits.stat().st_mtime_ns)
            waits.replace(audio)
            end(waits)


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
