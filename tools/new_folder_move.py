"""Moves a folder to a place that must not exist.

The system refuses in the call that moves, so what is already there stays as it is, also
an empty folder that came a moment before. A system or a disk with no such call is an
error: the plain rename of Linux would replace that empty folder."""

import ctypes
import os
import sys
from pathlib import Path

AT_FDCWD = -100
RENAME_NOREPLACE = 1


def moved(page: Path, folder: Path) -> None:
    if sys.platform == "win32":
        page.rename(folder)
        return
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    old, new = os.fsencode(page), os.fsencode(folder)
    if rename(AT_FDCWD, old, AT_FDCWD, new, RENAME_NOREPLACE):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(folder))
