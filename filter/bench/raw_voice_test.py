import ctypes
import json
import re
import sys
import uuid
from collections.abc import Generator, Iterator
from contextlib import closing, contextmanager, nullcontext

import numpy as np
import pytest
from bench import RawArea, dll, write_raw
from numpy.typing import DTypeLike, NDArray

from ritmelli.audio.ring import laid_out
from ritmelli.ports.shared_memory.run import Mapped, open_existing

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a Windows DLL")

NOW = 1 << 40
FIRST = 0x9C400001
SECOND = 0x9C400002
OF_ANOTHER_PROCESS = 0x1A2C0001
ABOUT = (3, 5, 48000)
SAMPLES = 32768
LONGEST = SAMPLES // 2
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


def spoken(seed: int, frames: int, channels: int = 1) -> NDArray[np.float32]:
    """A voice in steps of 1/1024, so that no sum of its channels is rounded."""
    steps = np.random.default_rng(seed).integers(-1024, 1025, (frames, channels))
    return (steps / 1024).astype(np.float32)


def test_a_reader_gets_each_block_as_written_also_past_the_end_of_the_area(
    name: str, access: str, fresh: NDArray[np.void]
) -> None:
    opened = RawArea(name, access)
    read = read_only(name, fresh.nbytes)
    assert read.memory.tobytes() == fresh.tobytes()
    usual = [(480, 1), (1, 2), (441, 4), (1024, 3)] * 20
    edges = [(LONGEST, 2), (LONGEST + 1, 1), (SAMPLES + 1, 1), (0, 2), (160, 2)]
    start = count = 0
    for n, (frames, channels) in enumerate(usual + edges):
        voice = spoken(n, frames, channels)
        voice[n % 5 :: 97, n % channels] = (0.5, np.nan, np.inf, -np.inf)[n % 4]
        heard = voice.mean(axis=1)
        heard[~np.isfinite(heard)] = 0
        about = (NOW + (10 * n if n % 3 else -n), 1 + n, 0xF0000000 + n, 8000 + n)
        write_raw(opened.at, voice, FIRST, *about)
        if 0 < frames <= LONGEST:
            fresh["blocks"][0, count % 64] = (start, *about, frames)
            fresh["samples"][0, (start + np.arange(frames)) % SAMPLES] = heard
            start, count = start + frames, count + 1
            fresh["owner"], fresh["owner_beat"] = FIRST, about[0]
            fresh["written"] = count
        assert read.memory.tobytes() == fresh.tobytes()
    opened.close(FIRST)
    fresh["owner"] = 0
    assert read.memory.tobytes() == fresh.tobytes()
    read.close()


def test_of_two_instances_one_writes_and_the_other_only_500_ms_after_its_last_block(
    fresh: NDArray[np.void],
) -> None:
    area = np.zeros_like(fresh)
    said: list[float] = []
    turns = (0, -1, 1, 300, 800, 801, 802, 1302, 5000)
    owners = (FIRST, SECOND, SECOND, FIRST, SECOND, SECOND, FIRST, FIRST, FIRST)
    for owner, ms in zip(owners, turns, strict=True):
        writes = ms in (0, 300, 801, 1302, 5000)
        voice = spoken(1 + ms, 441 + ms)
        before = area.tobytes()
        write_raw(area.ctypes.data, voice, owner, NOW + ms, *ABOUT)
        assert (area.tobytes() != before) is writes
        if writes:
            said += voice[:, 0].tolist()
            assert (area["owner"], area["owner_beat"]) == (owner, NOW + ms)
    assert area["samples"][0, : len(said)].tolist() == said
    assert area["written"] == 5


def test_an_area_that_the_user_made_first_is_refused_and_nothing_is_written_in_it(
    name: str, access: str, fresh: NDArray[np.void]
) -> None:
    squatter = RawArea(name, access + ANYONE)
    mapped = open_existing(name, fresh.nbytes)
    assert mapped is not None
    noise = np.random.default_rng(1).integers(0, 256, fresh.nbytes, np.uint8)
    mapped.memory[:] = noise
    refused = RawArea(name, access + ANYONE)
    assert refused.at is None
    write_raw(refused.at, spoken(1, 480), SECOND, NOW, *ABOUT)
    assert mapped.memory.tobytes() == noise.tobytes()
    mapped.close()
    squatter.close(FIRST)
    with pytest.raises(FileNotFoundError):
        read_only(name, 1)
    refused.close(SECOND)


def test_only_the_system_and_the_local_service_write_and_the_person_reads(
    name: str, access: str, fresh: NDArray[np.void]
) -> None:
    opened = RawArea(name, access)
    advapi = ctypes.WinDLL("advapi32")
    security = ctypes.create_string_buffer(1024)
    size = ctypes.byref(ctypes.c_uint32())
    for token in (nullcontext(), no_administrator()):
        with token, closing(read_only(name, fresh.nbytes)) as read:
            assert read.memory.tobytes() == fresh.tobytes()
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
        refused = RawArea(again, wrong)
        assert refused.at is None
        refused.close(SECOND)
    opened.close(FIRST)


def test_an_area_that_the_system_or_the_local_service_made_goes_on_with_each_instance(
    name: str, access: str, fresh: NDArray[np.void], any_maker: None
) -> None:
    for maker, after in (("SY", SECOND), ("LS", OF_ANOTHER_PROCESS)):
        text = f"O:{maker}{access}{ANYONE}"
        first = RawArea(name, text)
        write_raw(first.at, spoken(1, 480), FIRST, NOW, *ABOUT)
        second = RawArea(name, text)
        mapped = open_existing(name, fresh.nbytes)
        assert mapped is not None
        area = mapped.memory.view(fresh.dtype)
        write_raw(second.at, spoken(2, 480), after, NOW + 1, *ABOUT)
        assert (area["owner"], area["written"]) == (FIRST, 1)
        first.close(FIRST)
        write_raw(second.at, spoken(2, 480), after, NOW + 2, *ABOUT)
        assert (area["owner"], area["written"]) == (after, 2)
        RawArea(name, text).close(FIRST)
        assert (area["owner"], area["written"]) == (after, 2)
        second.close(after)
        mapped.close()
