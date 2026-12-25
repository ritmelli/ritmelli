from pathlib import Path
from struct import pack_into
from uuid import UUID

import pytest

from ritmelli.machine.dll_identity import Identity, identity

GUID = "00112233-4455-6677-8899-aabbccddeeff"
DEBUG_ID = f"{GUID}-1a"
STAMP = 0x694D8A10
SIZE = 0x5000
PDB = 2
POGO = 13


def dll(*kinds: int, stamp: int = STAMP, section: int = 2, at: int = 0x10) -> bytes:
    """A 64-bit DLL of three sections, or of as many as the numbered one asks for, with
    a debug entry of each kind from the byte at of that section on."""
    sections = max(3, section)
    data = bytearray(0xC00)
    pack_into("<I", data, 0x3C, 0x80)
    pack_into("<4s2xHI8xH", data, 0x80, b"PE", sections, stamp, 0xF0)
    pack_into("<I", data, 0x98 + 56, SIZE)
    for i in range(1, sections + 1):
        pack_into("<I4xI", data, 0x16C + 40 * i, 0x1000 * i, 0x200 + 0x200 * i)
    if kinds:
        pack_into("<2I", data, 0x98 + 160, 0x1000 * section + at, 28 * len(kinds))
    for i, kind in enumerate(kinds):
        entry = 0x200 + 0x200 * section + at + 28 * i
        pack_into("<I8xI", data, entry + 12, kind, 0x700)
    pack_into("<16sI", data, 0x704, UUID(GUID).bytes_le, 0x1A)
    return bytes(data)


@pytest.mark.parametrize(
    ("built", "debug_id"),
    [
        (dll(POGO, PDB), DEBUG_ID),
        (dll(PDB, section=4, at=0), DEBUG_ID),
        (dll(POGO), None),
        (dll(), None),
    ],
)
def test_a_dll_has_a_stamp_a_size_and_the_debug_id_of_its_pdb_if_it_has_one(
    tmp_path: Path, built: bytes, debug_id: str | None
) -> None:
    file = tmp_path / "micfx.dll"
    file.write_bytes(built)
    assert identity(file) == Identity(STAMP, SIZE, debug_id)


@pytest.mark.parametrize("data", [bytes(0xA00), dll(PDB)[:0x300]])
def test_a_file_that_is_no_dll_or_is_one_cut_short_has_no_identity(
    tmp_path: Path, data: bytes
) -> None:
    file = tmp_path / "micfx.dll"
    file.write_bytes(data)
    assert identity(file) is None
