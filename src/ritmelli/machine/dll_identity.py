"""The identity of a DLL: its stamp, the size of its image, and the debug id that it
shares with its .pdb alone. Two builds of one version have two identities. The layouts
are those of a 64-bit file: https://learn.microsoft.com/windows/win32/debug/pe-format"""

import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple
from uuid import UUID

HEADER_POINTER = 0x3C
HEADER = "<4s2xHI8xH58xI100x2I"
OPTIONAL_HEADER = 24
SECTION = "<12xI4xI16x"
DEBUG_ENTRY = "<12xI8xI"
CODEVIEW = 2


class Identity(NamedTuple):
    stamp: int
    size: int
    debug_id: str | None


def _read(file: BinaryIO, at: int, layout: str) -> tuple[Any, ...]:
    file.seek(at)
    return struct.unpack(layout, file.read(struct.calcsize(layout)))


def _rows(
    file: BinaryIO, at: int, layout: str, length: int
) -> Iterator[tuple[Any, ...]]:
    """A table cut short is a struct.error, also when the cut falls between two rows."""
    [table] = _read(file, at, f"{length}s")
    return struct.iter_unpack(layout, table)


def _debug_id(file: BinaryIO, at: int, length: int) -> str | None:
    """A linker writes debug entries of other kinds too, also with no .pdb."""
    entries = _rows(file, at, DEBUG_ENTRY, length)
    pdbs = (_read(file, data, "<4x16sI") for kind, data in entries if kind == CODEVIEW)
    return next((f"{UUID(bytes_le=guid)}-{age:x}" for guid, age in pdbs), None)


def identity(path: Path) -> Identity | None:
    """None when the file is no DLL, or is one cut short before the end of its debug
    id. An .exe has the same header, so it has one too."""
    with path.open("rb") as file:
        try:
            [header] = _read(file, HEADER_POINTER, "<I")
            signature, count, stamp, optional, size, address, length = _read(
                file, header, HEADER
            )
            if signature != b"PE\0\0":
                return None
            table = header + OPTIONAL_HEADER + optional
            sections = _rows(file, table, SECTION, struct.calcsize(SECTION) * count)
            below = [raw + address - at for at, raw in sections if at <= address]
            debug_id = _debug_id(file, below[-1], length) if below else None
        except struct.error:
            return None
    return Identity(stamp, size, debug_id)
