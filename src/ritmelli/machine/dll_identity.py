"""The identity of a DLL: its stamp, the size of its image, and the debug id that it
shares with its .pdb alone. Two builds of one version have two identities. The layouts
are those of a 64-bit file: https://learn.microsoft.com/windows/win32/debug/pe-format"""

import struct
from itertools import batched
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple
from uuid import UUID

HEADER_POINTER = 0x3C
HEADER = "<4s2xHI8xH58xI100x2I"
OPTIONAL_HEADER = 24
SECTION = "12xI4xI16x"
DEBUG_ENTRY = "12xI8xI"
CODEVIEW = 2


class Identity(NamedTuple):
    stamp: int
    size: int
    debug_id: str | None


def _read(file: BinaryIO, at: int, layout: str) -> tuple[Any, ...]:
    file.seek(at)
    return struct.unpack(layout, file.read(struct.calcsize(layout)))


def _debug_id(file: BinaryIO, at: int, length: int) -> str | None:
    """A linker writes debug entries of other kinds too, also with no .pdb."""
    count = length // struct.calcsize(DEBUG_ENTRY)
    entries = batched(_read(file, at, "<" + DEBUG_ENTRY * count), 2)
    pdbs = (_read(file, data, "<4x16sI") for kind, data in entries if kind == CODEVIEW)
    return next((f"{UUID(bytes_le=guid)}-{age:x}" for guid, age in pdbs), None)


def identity(path: Path) -> Identity | None:
    """None when the file is no DLL. An .exe has the same header, so it has one too."""
    with path.open("rb") as file:
        try:
            [header] = _read(file, HEADER_POINTER, "<I")
            signature, count, stamp, optional, size, address, length = _read(
                file, header, HEADER
            )
        except struct.error:
            return None
        if signature != b"PE\0\0":
            return None
        table = _read(file, header + OPTIONAL_HEADER + optional, "<" + SECTION * count)
        below = [raw + address - at for at, raw in batched(table, 2) if at <= address]
        debug_id = _debug_id(file, below[-1], length) if below else None
        return Identity(stamp, size, debug_id)
