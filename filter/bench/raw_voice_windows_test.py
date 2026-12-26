"""For a throwaway branch: what Windows itself says of the raw voice area."""

import ctypes
import getpass
import time

import pytest
import raw_voice_test
from bench import RawVoice, dll
from filter_test import pytestmark as pytestmark
from raw_voice_open_test import ANYONE, READ_CONTROL
from raw_voice_open_test import any_maker as any_maker
from raw_voice_open_test import name as name
from raw_voice_test import FIRST, SECOND
from raw_voice_test import fresh as fresh

READ, WRITE = 4, 2
OWNER_AND_RIGHTS = 1 | 4


def real_access() -> str:
    real = dll().bench_raw_access
    real.restype = ctypes.c_wchar_p
    return real()


def security_of(name: str) -> str:
    """The owner and the rights that Windows has for the map of that name."""
    import _winapi

    advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
    handle = _winapi.OpenFileMapping(READ_CONTROL, False, name)
    held, size = ctypes.create_string_buffer(1024), ctypes.c_uint32()
    at, text = ctypes.c_void_p(handle), ctypes.c_wchar_p()
    assert advapi.GetKernelObjectSecurity(at, OWNER_AND_RIGHTS, held, 1024, ctypes.byref(size))
    to_text = advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW
    assert to_text(held, 1, OWNER_AND_RIGHTS, ctypes.byref(text), None)
    said = text.value or ""
    kernel.LocalFree(text)
    _winapi.CloseHandle(handle)
    return said


def asked(name: str, rights: int) -> str:
    """What Windows answers to this program when it asks for those rights."""
    import _winapi

    try:
        _winapi.CloseHandle(_winapi.OpenFileMapping(rights, False, name))
    except OSError as error:
        return f"refused, error {getattr(error, 'winerror', 5)}"
    return "given"


@pytest.mark.parametrize("turn", range(1, 21))
def test_the_late_owner_again(
    turn: int,
    fresh: object,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    made: list[int] = []

    def counted(owner: int, at: int | None = None) -> RawVoice:
        made.append(owner)
        return RawVoice(owner, at)

    monkeypatch.setattr(raw_voice_test, "RawVoice", counted)
    began = time.perf_counter()
    try:
        raw_voice_test.test_an_old_owner_that_ends_its_block_late_does_not_take_the_count_back(fresh)
    finally:
        ms = (time.perf_counter() - began) * 1000
        with capsys.disabled():
            print(f"\nlate owner, turn {turn}: {len(made) // 2} of 3 tries, {ms:.0f} ms", end="")


def test_the_rights_of_the_area_as_the_filter_makes_it(
    name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = RawVoice(FIRST)
    assert raw.open(name, real_access()) is not None
    lines = [
        f"the text of the header: {real_access()}",
        f"what Windows has: {security_of(name)}",
        f"this program, run by {getpass.getuser()}, asks to read: {asked(name, READ)}",
        f"and to write: {asked(name, WRITE)}",
        f"and for all: {asked(name, 0xF001F)}",
    ]
    raw.close(0)
    with capsys.disabled():
        print(*[f"\nrights: {line}" for line in lines], end="")
    assert lines[3].endswith("refused, error 5") and lines[4].endswith("refused, error 5")


def test_who_may_have_made_the_area(
    name: str, any_maker: None, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = []
    for owner, opens in (("", False), ("O:BA", False), ("O:NS", False), ("O:SY", True), ("O:LS", True)):
        first, second = RawVoice(FIRST), RawVoice(SECOND)
        text = f"{owner}{real_access()}{ANYONE}"
        assert first.open(name, text) is not None
        said = security_of(name).split("D:")[0]
        opened = second.open(name, text) is not None
        lines.append((owner or "the user", said, "taken" if opened else "refused", opened is opens))
        second.close(0)
        first.close(0)
    with capsys.disabled():
        print(*[f"\nmade by {who} ({said}): {what}" for who, said, what, _ in lines], end="")
    assert all(right for *_, right in lines)
