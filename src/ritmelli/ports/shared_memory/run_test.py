import ctypes
import mmap
import os
import sys
import time
import uuid

import pytest

from ritmelli.ports.shared_memory.run import open_existing, open_read_only, tick_ms

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows shared memory")

SIZE = 65536
MEM_MAPPED = 0x40000


class MemoryBasicInformation(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", ctypes.c_uint32),
        ("PartitionId", ctypes.c_uint16),
        ("RegionSize", ctypes.c_size_t),
        ("State", ctypes.c_uint32),
        ("Protect", ctypes.c_uint32),
        ("Type", ctypes.c_uint32),
    ]


def unique() -> str:
    return f"ritmelli-test-{uuid.uuid4().hex}"


def mapped_at(address: int) -> bool:
    region = MemoryBasicInformation()
    query = ctypes.WinDLL("kernel32").VirtualQuery
    query(ctypes.c_void_p(address), ctypes.byref(region), ctypes.sizeof(region))
    return region.Type == MEM_MAPPED


def test_a_map_that_exists_opens_and_both_sides_see_the_same_bytes() -> None:
    name = unique()
    with mmap.mmap(-1, SIZE, tagname=name) as made:
        mapped = open_existing(name, SIZE)
        assert mapped is not None
        mapped.memory[-1] = 7
        assert made[-1] == 7
        assert not os.get_handle_inheritable(mapped.handle)
        mapped.close()


def test_a_view_past_the_map_gives_none_and_holds_nothing_open() -> None:
    name = unique()
    with mmap.mmap(-1, SIZE, tagname=name):
        assert open_existing(name, SIZE + 1) is None
    assert open_existing(name, SIZE) is None


def test_close_unmaps_the_view_and_closes_the_handle_once() -> None:
    name = unique()
    with mmap.mmap(-1, SIZE, tagname=name):
        mapped = open_existing(name, SIZE)
        assert mapped is not None
        address = mapped.memory.ctypes.data
        assert mapped_at(address)
        mapped.close()
        mapped.close()
        assert not mapped_at(address)
    assert open_existing(name, SIZE) is None


def test_a_map_opened_read_only_takes_no_write_and_leaves_nothing_open() -> None:
    name = unique()
    with mmap.mmap(-1, SIZE, tagname=name) as made:
        mapped = open_read_only(name, SIZE)
        assert mapped is not None
        made[-1] = 7
        assert mapped.memory[-1] == 7
        assert not mapped.memory.flags.writeable
        assert not os.get_handle_inheritable(mapped.handle)
        mapped.close()
        assert open_read_only(name, SIZE + 1) is None
    assert open_read_only(name, SIZE) is None


def test_tick_ms_is_the_clock_the_filter_reads() -> None:
    first = tick_ms()
    time.sleep(0.02)
    kernel = ctypes.WinDLL("kernel32")
    ticks = ctypes.WINFUNCTYPE(ctypes.c_uint64)(("GetTickCount64", kernel))()
    assert first < tick_ms()
    assert abs(tick_ms() - ticks) < 1000
