import ctypes
import json
import re
import uuid
from collections.abc import Generator, Iterator
from contextlib import closing, contextmanager, nullcontext

import numpy as np
import pytest
from bench import RawVoice, dll
from filter_test import NOW, noise
from filter_test import pytestmark as pytestmark
from numpy.typing import DTypeLike, NDArray

from ritmelli.audio.ring import laid_out
from ritmelli.ports.shared_memory.run import Mapped, open_existing

FIRST = 0x9C400001
SECOND = 0x9C400002
OF_ANOTHER_PROCESS = 0x1A2C0001
ABOUT = (3, 5, 48000)
SAMPLES = 32768
LONGEST = SAMPLES // 4
ANYONE = "(A;;GA;;;WD)"
READ_CONTROL = 0x20000
SE_RESTORE_PRIVILEGE = 18
TOKEN_DUPLICATE_AND_QUERY = 10
LUA_TOKEN = 4


@pytest.fixture
def fresh(pytestconfig: pytest.Config) -> NDArray[np.void]:
    """What a reader finds in a new area, by the layout file alone."""
    file = pytestconfig.rootpath / "filter/abi/raw_voice.layout.json"
    layout = json.loads(file.read_text("utf-8"))

    def struct(name: str, **arrays: DTypeLike) -> np.dtype[np.void]:
        numbers = {f["name"]: f"<u{f['size']}" for f in layout[name]["fields"]}
        return laid_out(layout[name], numbers | arrays)

    blocks = struct("RawVoiceBlock"), 64
    area = np.zeros(1, struct("RawVoiceArea", blocks=blocks, samples=("<f4", SAMPLES)))
    area["magic"], area["version"] = layout["magic"], layout["version"]
    return area


def take_turns(
    fresh: NDArray[np.void], *turns: tuple[int, int, int | None, int, int, int]
) -> None:
    """Instances of the filter on one plain memory. A turn is the id of one, the ms of
    its block and those of the second reading of its clock, or None when it frees the
    place. Then what the area has: the owner, the ms of the last beat and the blocks."""
    area, wanted = fresh.copy(), fresh.copy()
    ids = {turn[0] for turn in turns}
    instances = {each: RawVoice(each, area.ctypes.data) for each in ids}
    start = 0
    for who, ms, later, owner, beat, written in turns:
        voice = noise(written, 441 + written, 1)
        if later is None:
            instances[who].free(NOW + ms)
        else:
            instances[who].write(voice, NOW + ms, NOW + later, *ABOUT)
        if written > wanted["written"]:
            block = (start, NOW + ms, *ABOUT, len(voice))
            wanted["blocks"][0, written - 1] = block
            wanted["samples"][0, start : start + len(voice)] = voice[:, 0]
            start += len(voice)
        wanted["owner"], wanted["owner_beat"] = owner, NOW + beat
        wanted["written"] = written
        both = area.view(np.uint8), wanted.view(np.uint8)
        np.testing.assert_array_equal(*both, f"at {ms} ms")


def test_a_reader_gets_each_block_as_written_also_past_the_end_of_the_area(
    fresh: NDArray[np.void],
) -> None:
    area = fresh.copy()
    raw = RawVoice(FIRST, area.ctypes.data)
    usual = [(480, 1), (1, 2), (441, 4), (1024, 3)] * 20
    edges = [(LONGEST, 2), (LONGEST + 1, 1), (SAMPLES + 1, 1), (0, 2), (160, 2)]
    start = count = 0
    for n, (frames, channels) in enumerate(usual + edges):
        voice = noise(n, frames, channels)
        voice[n % 5 :: 97, n % channels] = (0.5, np.nan, np.inf, -np.inf)[n % 4]
        heard = voice.mean(axis=1)
        heard[~np.isfinite(heard)] = 0
        now = NOW + (10 * n if n % 3 else -n)
        about = (1 + n, 0xF0000000 + n, 8000 + n)
        raw.write(voice, now, now + 1, *about)
        if 0 < frames <= LONGEST:
            fresh["blocks"][0, count % 64] = (start, now, *about, frames)
            fresh["samples"][0, (start + np.arange(frames)) % SAMPLES] = heard
            start, count = start + frames, count + 1
            fresh["owner"], fresh["owner_beat"] = FIRST, now
            fresh["written"] = count
        np.testing.assert_array_equal(area.view(np.uint8), fresh.view(np.uint8))


def test_who_takes_the_place_of_a_stopped_owner_only_beats_for_500_ms_more(
    fresh: NDArray[np.void],
) -> None:
    take_turns(
        fresh,
        (FIRST, 0, 900, FIRST, 0, 1),
        (SECOND, -1, -1, FIRST, 0, 1),
        (SECOND, 1, 1, FIRST, 0, 1),
        (SECOND, 2, None, FIRST, 0, 1),
        (FIRST, 300, 300, FIRST, 300, 2),
        (SECOND, 800, 800, FIRST, 300, 2),
        (SECOND, 801, 840, SECOND, 801, 2),
        (FIRST, 841, 841, SECOND, 801, 2),
        (SECOND, 1340, 1340, SECOND, 1340, 2),
        (SECOND, 1341, 1341, SECOND, 1341, 3),
        (SECOND, 5000, 5000, SECOND, 5000, 4),
        (FIRST, 5501, 5501, FIRST, 5501, 4),
        (FIRST, 9000, 9000, FIRST, 9000, 5),
    )


def test_a_place_that_its_owner_freed_is_written_at_once_and_a_wait_frees_nothing(
    fresh: NDArray[np.void],
) -> None:
    other = OF_ANOTHER_PROCESS
    take_turns(
        fresh,
        (FIRST, 0, 0, FIRST, 0, 1),
        (other, 1, None, FIRST, 0, 1),
        (FIRST, 2, None, 0, 0, 1),
        (other, 2, 900, other, 2, 2),
        (FIRST, 503, 540, FIRST, 503, 2),
        (FIRST, 1040, None, FIRST, 503, 2),
        (FIRST, 1041, None, 0, 503, 2),
        (other, 1041, 1041, other, 1041, 3),
        (FIRST, 1542, 3000, FIRST, 1542, 3),
        (other, 2043, 2043, other, 2043, 3),
        (other, 2544, 2544, other, 2544, 4),
        (FIRST, 3000, 3000, other, 2544, 4),
        (other, 3001, None, 0, 2544, 4),
        (FIRST, 3001, 3001, FIRST, 3001, 5),
        (FIRST, 3002, None, 0, 3001, 5),
    )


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
    refused.write(noise(1, 480, 1), NOW, NOW, *ABOUT)
    refused.free(NOW)
    np.testing.assert_array_equal(mapped.memory, theirs)
    mapped.close()
    squatter.close(NOW)
    with pytest.raises(FileNotFoundError):
        read_only(name, 1)
    refused.close(NOW)


def test_only_the_system_and_the_local_service_write_and_the_person_reads(
    name: str, access: str, fresh: NDArray[np.void]
) -> None:
    raw, refused = RawVoice(FIRST), RawVoice(SECOND)
    at = raw.open(name, access)
    assert at is not None
    advapi = ctypes.WinDLL("advapi32")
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
    for again, wrong in ((name, access), (f"{name}b", "no access")):
        assert refused.open(again, wrong) is None
    with closing(read_only(name, fresh.nbytes)) as read:
        raw.write(noise(1, 480, 1), NOW, NOW, *ABOUT)
        area = read.memory.view(fresh.dtype)
        assert (area["owner"], area["written"]) == (FIRST, 1)
        np.testing.assert_array_equal(area["samples"][0, :480], noise(1, 480))
        raw.close(NOW)
        raw.close(NOW)
        assert (area["owner"], area["written"]) == (0, 1)
    assert not ctypes.WinDLL("kernel32").UnmapViewOfFile(ctypes.c_void_p(at))


def test_an_area_that_the_system_or_the_local_service_made_goes_on_with_each_instance(
    name: str, access: str, fresh: NDArray[np.void], any_maker: None
) -> None:
    for maker, other in (("SY", SECOND), ("LS", OF_ANOTHER_PROCESS)):
        text = f"O:{maker}{access}{ANYONE}"
        first, second = RawVoice(FIRST), RawVoice(other)
        first.open(name, text)
        first.write(noise(1, 480, 1), NOW, NOW, *ABOUT)
        second.open(name, text)
        mapped = open_existing(name, fresh.nbytes)
        assert mapped is not None
        area = mapped.memory.view(fresh.dtype)
        assert (area["owner"], area["written"]) == (FIRST, 1)
        first.close(NOW + 1)
        second.write(noise(2, 480, 1), NOW + 1, NOW + 1, *ABOUT)
        assert (area["owner"], area["written"]) == (other, 2)
        for ms, later, closes, owner, written in (
            (2, 2, 2, other, 2),
            (502, 540, 1040, FIRST, 2),
            (1040, 1040, 1040, FIRST, 2),
            (1041, 1041, 1042, 0, 3),
        ):
            first.open(name, text)
            first.write(noise(3, 480, 1), NOW + ms, NOW + later, *ABOUT)
            first.close(NOW + closes)
            assert (area["owner"], area["written"]) == (owner, written)
        second.close(NOW + 1042)
        mapped.close()
