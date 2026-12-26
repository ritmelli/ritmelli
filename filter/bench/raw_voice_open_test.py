import ctypes
import re
import uuid
from collections.abc import Generator, Iterator
from contextlib import closing, contextmanager, nullcontext

import numpy as np
import pytest
from bench import RawVoice, dll
from filter_test import NOW, noise
from filter_test import pytestmark as pytestmark
from numpy.typing import NDArray
from raw_voice_test import (
    ABOUT,
    FIRST,
    OF_ANOTHER_PROCESS,
    SECOND,
    UP_TO_HALF,
    read_back,
    spoken,
)
from raw_voice_test import fresh as fresh

from ritmelli.ports.shared_memory.run import Mapped, open_existing

ANYONE = "(A;;GA;;;WD)"
READ_CONTROL = 0x20000
SE_RESTORE_PRIVILEGE = 18
TOKEN_DUPLICATE_AND_QUERY = 10
LUA_TOKEN = 4
PAGE_READWRITE = 4


@pytest.fixture
def access() -> str:
    """Who may write and who may read, as the header says. The user of the tests may not
    count as the person logged on, so everyone gets the rule of that person too."""
    real = dll().bench_raw_access
    real.restype = ctypes.c_wchar_p
    return re.sub(r"(\([^(]*)IU\)", r"\1IU)\1WD)", real())


@pytest.fixture
def name() -> Iterator[str]:
    name = rf"Local\RitmelliTest{uuid.uuid4().hex}"
    yield name
    with pytest.raises(FileNotFoundError):
        read_only(name, 1)


@pytest.fixture
def any_maker() -> Iterator[None]:
    """Lets the test make an area that the system or a service owns."""
    was = ctypes.c_ubyte()
    allow = ctypes.WinDLL("ntdll").RtlAdjustPrivilege
    if allow(SE_RESTORE_PRIVILEGE, True, False, ctypes.byref(was)):
        pytest.skip("only an administrator makes an area that another one owns")
    yield
    allow(SE_RESTORE_PRIVILEGE, was, False, ctypes.byref(was))


@contextmanager
def no_administrator() -> Generator[None]:
    """This thread as Windows runs a program that nobody ran as administrator."""
    advapi = ctypes.WinDLL("advapi32")
    whole, cut = ctypes.c_void_p(), ctypes.c_void_p()
    process, rights = ctypes.c_void_p(-1), TOKEN_DUPLICATE_AND_QUERY
    assert advapi.OpenProcessToken(process, rights, ctypes.byref(whole))
    none = (0, None) * 3
    assert advapi.CreateRestrictedToken(whole, LUA_TOKEN, *none, ctypes.byref(cut))
    assert advapi.ImpersonateLoggedOnUser(cut)
    try:
        assert not ctypes.WinDLL("shell32").IsUserAnAdmin()
        yield
    finally:
        assert advapi.RevertToSelf()
        ctypes.WinDLL("kernel32").CloseHandle(cut)
        ctypes.WinDLL("kernel32").CloseHandle(whole)


def read_only(name: str, size: int) -> Mapped:
    import _winapi

    reads = _winapi.FILE_MAP_READ
    handle = _winapi.OpenFileMapping(reads | READ_CONTROL, False, name)
    return Mapped(handle, _winapi.MapViewOfFile(handle, reads, 0, 0, size), size)


def map_of_the_system(name: str, access: str, size: int) -> ctypes.c_void_p:
    """A map of `size` bytes that the system owns, with nothing written in it yet."""
    kernel, advapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32")
    nowhere, security = ctypes.c_void_p(-1), (ctypes.c_void_p * 3)(24)
    read = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    assert read(f"O:SY{access}", 1, ctypes.byref(security, 8), None)
    made = kernel.CreateFileMappingW(nowhere, security, PAGE_READWRITE, 0, size, name)
    kernel.LocalFree(ctypes.c_void_p(security[1]))
    return ctypes.c_void_p(made)


def open_maps_of_the_system(name: str, access: str, fresh: NDArray[np.void]) -> None:
    """One too small for the area, which is let go of, and a whole one, made ready."""
    for size in (4096, fresh.nbytes):
        made, whole = map_of_the_system(name, access, size), size > 4096
        raw = RawVoice(SECOND)
        assert (raw.open(name, access) is not None) is whole
        with closing(read_only(name, size)) as read:
            wanted = fresh.view(np.uint8) if whole else 0
            np.testing.assert_array_equal(read.memory, wanted)
        if whole:
            raw.close(NOW)
        ctypes.WinDLL("kernel32").CloseHandle(made)


def lose_the_place_in_a_wait_and_close(
    name: str, text: str, loser: RawVoice, other: RawVoice
) -> None:
    other.open(name, text)
    other.write(noise(4, 480, 1), NOW + 1043, NOW + 1043, *ABOUT)
    loser.open(name, text)
    loser.write(noise(5, 480, 1), NOW + 1544, NOW + 1600, *ABOUT)
    other.write(noise(6, 480, 1), NOW + 2045, NOW + 2045, *ABOUT)
    loser.close(NOW + 2050)


def hand_over(name: str, text: str, other: int, fresh: NDArray[np.void]) -> None:
    first, second = RawVoice(FIRST), RawVoice(other)
    first.open(name, text)
    first.write(spoken(1, 480, 1), NOW, NOW, *ABOUT)
    second.open(name, text)
    mapped = open_existing(name, fresh.nbytes)
    assert mapped is not None
    area = mapped.memory.view(fresh.dtype)
    second.write(spoken(2, 480, 1), NOW + 1, NOW + 1, *ABOUT)
    assert (area["owner"], area["written"]) == (FIRST, 1)
    first.close(NOW + 1)
    second.write(spoken(2, 480, 1), NOW + 2, NOW + 2, *ABOUT)
    assert (area["owner"], area["written"]) == (other, 2)
    first.open(name, text)
    first.close(NOW + 2)
    assert (area["owner"], area["written"]) == (other, 2)
    second.close(NOW + 2)
    mapped.close()


def test_a_reader_of_an_open_area_gets_each_block_as_written(
    name: str, access: str, fresh: NDArray[np.void]
) -> None:
    raw = RawVoice(FIRST)
    assert raw.open(name, access) is not None
    read = read_only(name, fresh.nbytes)
    np.testing.assert_array_equal(read.memory, fresh.view(np.uint8))
    read_back(raw, read.memory, fresh, UP_TO_HALF, spoken)
    raw.close(NOW)
    fresh["owner"] = 0
    np.testing.assert_array_equal(read.memory, fresh.view(np.uint8))
    read.close()


def test_an_area_that_the_user_made_first_is_refused_and_nothing_is_written_in_it(
    name: str, access: str, fresh: NDArray[np.void]
) -> None:
    squatter, refused = RawVoice(FIRST), RawVoice(SECOND)
    squatter.open(name, access + ANYONE)
    mapped = open_existing(name, fresh.nbytes)
    assert mapped is not None
    theirs = np.random.default_rng(1).integers(0, 256, fresh.nbytes, np.uint8)
    mapped.memory[:] = theirs
    assert refused.open(name, access + ANYONE) is None
    refused.write(spoken(1, 480, 1), NOW, NOW, *ABOUT)
    refused.write(noise(1, 480, 1), NOW, NOW, *ABOUT)
    refused.free(NOW)
    np.testing.assert_array_equal(mapped.memory, theirs)
    mapped.close()
    squatter.close(NOW)
    with pytest.raises(FileNotFoundError):
        read_only(name, 1)
    assert refused.open(name, access) is not None
    refused.close(NOW)


def test_only_the_system_and_the_local_service_write_and_the_person_reads(
    name: str, access: str, fresh: NDArray[np.void]
) -> None:
    raw, refused = RawVoice(FIRST), RawVoice(SECOND)
    at = raw.open(name, access)
    assert at is not None
    advapi = ctypes.WinDLL("advapi32")
    kernel = ctypes.WinDLL("kernel32")
    security = ctypes.create_string_buffer(1024)
    size = ctypes.byref(ctypes.c_uint32())
    for token in (nullcontext(), no_administrator()):
        with token, closing(read_only(name, fresh.nbytes)) as read:
            np.testing.assert_array_equal(read.memory, fresh.view(np.uint8))
            assert open_existing(name, fresh.nbytes) is None
            handle = ctypes.c_void_p(read.handle)
            assert advapi.GetKernelObjectSecurity(handle, 4, security, 1024, size)
    text = ctypes.c_wchar_p()
    to_text = advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW
    assert to_text(security, 1, 4, ctypes.byref(text), None)
    whole, reads = "CCDCLCSWRPSDRCWDWO", "CCLCRC"
    wanted = f"(A;;{whole};;;SY)(A;;{whole};;;LS)(A;;{reads};;;IU)(A;;{reads};;;WD)"
    assert re.sub(r"^D:\w*", "", text.value or "") == wanted
    kernel.LocalFree(text)
    for again, wrong in ((name, access), (f"{name}b", "no access")):
        assert refused.open(again, wrong) is None
        refused.close(NOW)
    with closing(read_only(name, fresh.nbytes)) as read:
        raw.write(noise(1, 480, 1), NOW, NOW, *ABOUT)
        area = read.memory.view(fresh.dtype)
        assert (area["owner"], area["written"]) == (FIRST, 1)
        np.testing.assert_array_equal(area["samples"][0, :480], noise(1, 480))
        left = area.copy()
        raw.close(NOW)
        others = [kernel.CreateEventW(None, True, False, None) for _ in range(1000)]
        raw.close(NOW)
        assert all(kernel.CloseHandle(ctypes.c_void_p(each)) for each in others)
        assert (area["owner"], area["written"]) == (0, 1)
        left["owner"] = 0
        np.testing.assert_array_equal(read.memory, left.view(np.uint8))
    assert not ctypes.WinDLL("kernel32").UnmapViewOfFile(ctypes.c_void_p(at))


def test_an_area_that_the_system_or_the_local_service_made_goes_on_with_each_instance(
    name: str, access: str, fresh: NDArray[np.void], any_maker: None
) -> None:
    stranger = RawVoice(FIRST)
    stranger.open(name, f"O:NS{access}{ANYONE}")
    assert RawVoice(SECOND).open(name, access + ANYONE) is None
    stranger.close(NOW)
    stranger.open(f"{name}b", access)
    open_maps_of_the_system(name, access + ANYONE, fresh)
    for maker, other in (("SY", SECOND), ("LS", OF_ANOTHER_PROCESS)):
        text = f"O:{maker}{access}{ANYONE}"
        hand_over(name, text, other, fresh)
        first, second = RawVoice(FIRST), RawVoice(other)
        first.open(name, text)
        first.write(noise(1, 480, 1), NOW, NOW, *ABOUT)
        mapped = open_existing(name, fresh.nbytes)
        assert mapped is not None
        assert open_existing(name, fresh.nbytes + 4096) is None
        left = mapped.memory.copy()
        second.open(name, text)
        second.write(noise(2, 480, 1), NOW + 1, NOW + 1, *ABOUT)
        np.testing.assert_array_equal(mapped.memory, left)
        area = mapped.memory.view(fresh.dtype)
        assert (area["owner"], area["written"]) == (FIRST, 1)
        first.close(NOW + 1)
        second.write(noise(2, 480, 1), NOW + 1, NOW + 1, *ABOUT)
        assert (area["owner"], area["written"]) == (other, 2)
        first.open(name, text)
        first.close(NOW + 2)
        assert (area["owner"], area["written"]) == (other, 2)
        for ms, later, closes, owner, beat, written in (
            (2, 2, 2, other, 1, 2),
            (502, 540, 1040, FIRST, 1040, 2),
            (1040, 1040, 1040, FIRST, 1040, 2),
            (1041, 1041, 1042, 0, 1041, 3),
        ):
            assert first.open(name, "no access") is None
            assert first.open(f"{name}b", access) is None
            first.open(name, text)
            first.write(noise(3, 480, 1), NOW + ms, NOW + later, *ABOUT)
            first.close(NOW + closes)
            first.free(NOW + closes)
            assert (area["owner"], area["written"]) == (owner, written)
            assert area["owner_beat"] == NOW + beat
        second.close(NOW + 1042)
        lose_the_place_in_a_wait_and_close(name, text, first, second)
        assert (area["owner"], area["owner_beat"]) == (other, NOW + 2045)
        second.close(NOW + 2050)
        mapped.close()
    stranger.close(NOW)
