import ctypes
import sys
from collections.abc import Sequence
from typing import Any, ClassVar

import pytest

from ritmelli.ports.win_volume import com, run
from ritmelli.ports.win_volume.effects import SetMicVolume

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Core Audio")

ENDPOINTS = [
    (1, 1, "{0.0.1.00000000}.{5D2A-A1}", "IN 2 (2- BEHRINGER UMC 404HD 192k)"),
    (0, 1, "{0.0.0.00000000}.{7e1f-d4}", "Speakers (USB)"),
]
DEFAULTS = {(1, 1): "Line In (USB)"}
NAME_READ = ("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 14, 24)
SDK_ORDER = ["GetCount", "GetAt", "GetValue", "Activate", "OpenPropertyStore", "GetId"]
E_NOTFOUND = 0x80070490 - (1 << 32)
VT_LPWSTR = 31


def give_text(text: str, value: Any) -> int:
    failure: int = ctypes.windll.shlwapi.SHStrDupW(text, ctypes.byref(value[0], 8))
    if not failure:
        value[0].head = VT_LPWSTR
    return failure


def fake_device(audio: Any) -> Any:
    from comtypes import COMObject

    duplicate = ctypes.windll.shlwapi.SHStrDupW

    class Device(COMObject):
        _com_interfaces_: ClassVar[list[Any]] = [audio.IMMDevice, audio.IPropertyStore]

        def __init__(self, endpoint: str, name: str | None) -> None:
            self.endpoint, self.name = endpoint, name

        def IMMDevice_GetId(self, this: Any, endpoint: Any) -> int:
            return duplicate(self.endpoint, endpoint)

        def OpenPropertyStore(self, mode: int) -> Any:
            if mode:
                raise PermissionError(mode)
            return self.QueryInterface(audio.IPropertyStore)

        def IPropertyStore_GetValue(self, this: Any, key: Any, value: Any) -> int:
            read = (str(key[0].fmtid), key[0].pid, ctypes.sizeof(value[0]))
            if read != NAME_READ or self.name is None:
                return 0
            return give_text(self.name, value)

    return Device


def fake_enumerator(
    audio: Any, endpoints: Sequence[tuple[int, int, str, str | None]]
) -> Any:
    from comtypes import COMObject, ReturnHRESULT

    device = fake_device(audio)
    both = [audio.IMMDeviceEnumerator, audio.IMMDeviceCollection]

    class Enumerator(COMObject):
        _com_interfaces_: ClassVar[list[Any]] = both
        found: tuple[Any, ...] = ()

        @classmethod
        def alive(cls) -> int:
            return len(cls._instances_)

        def EnumAudioEndpoints(self, flow: int, mask: int) -> Any:
            self.found = tuple(
                device(e, n) for f, s, e, n in endpoints if f == flow and s & mask
            )
            return self.QueryInterface(audio.IMMDeviceCollection)

        def GetCount(self) -> int:
            return len(self.found)

        def Item(self, index: int) -> Any:
            return self.found[index].QueryInterface(audio.IMMDevice)

        def GetDefaultAudioEndpoint(self, flow: int, role: int) -> Any:
            if (flow, role) not in DEFAULTS:
                raise ReturnHRESULT(E_NOTFOUND, "no device")
            return device("", DEFAULTS[flow, role]).QueryInterface(audio.IMMDevice)

    return Enumerator


def log_releases(monkeypatch: pytest.MonkeyPatch, log: list[str]) -> None:
    ole32, read = ctypes.windll.ole32, ctypes.wstring_at
    clear, free = ole32.PropVariantClear, ole32.CoTaskMemFree

    def cleared(value: Any) -> int:
        kind = ctypes.cast(value, ctypes.POINTER(ctypes.c_ushort))[0]
        log.append(f"clear {kind}")
        return clear(value)

    def freed(text: Any) -> None:
        log.append(f"free {read(text)}")
        free(text)

    monkeypatch.setattr(ole32, "PropVariantClear", cleared)
    monkeypatch.setattr(ole32, "CoTaskMemFree", freed)


def test_core_audio_lists_leave_no_pointer(monkeypatch: pytest.MonkeyPatch) -> None:
    com.enter_com()
    import comtypes

    audio = run.core_audio()
    order = [m.name for m in audio.IPropertyStore._methods_ + audio.IMMDevice._methods_]
    enumerator = fake_enumerator(audio, ENDPOINTS)
    log: list[str] = []

    def create(clsid: Any, interface: Any) -> Any:
        log.append("create")
        return enumerator().QueryInterface(interface)

    monkeypatch.setattr(run, "enter_com", lambda: log.append("enter"))
    monkeypatch.setattr(comtypes, "CoCreateInstance", create)
    log_releases(monkeypatch, log)
    assert run.devices() == run.Devices(
        inputs=("IN 2 (2- BEHRINGER UMC 404HD 192k)",),
        outputs=("Speakers (USB)",),
        default_input="Line In (USB)",
        default_output=None,
    )
    assert (log, enumerator.alive()) == (["enter", "create", *["clear 31"] * 3], 0)
    assert run.capture_names() == {
        "{5d2a-a1}": "IN 2 (2- BEHRINGER UMC 404HD 192k)",
    }
    read = ["enter", "create", f"free {ENDPOINTS[0][2]}", "clear 31"]
    assert (log[5:], enumerator.alive()) == (read, 0)
    assert order == SDK_ORDER


def test_a_text_that_cannot_be_read_still_goes_back_to_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    com.enter_com()
    import comtypes

    audio = run.core_audio()
    enumerator, returned = fake_enumerator(audio, ENDPOINTS), list[str]()
    value = audio.IPropertyStore._methods_[2].argtypes[1]._type_

    def create(clsid: Any, interface: Any) -> Any:
        return enumerator().QueryInterface(interface)

    def unreadable(memory: Any) -> str:
        raise MemoryError

    monkeypatch.setattr(comtypes, "CoCreateInstance", create)
    log_releases(monkeypatch, returned)
    monkeypatch.setattr(value, "text", property(unreadable))
    with pytest.raises(MemoryError):
        run.devices()
    assert returned == ["clear 31"]
    monkeypatch.setattr(ctypes, "wstring_at", unreadable)
    with pytest.raises(MemoryError):
        run.capture_names()
    assert returned == ["clear 31", f"free {ENDPOINTS[0][2]}"]


def test_a_name_windows_leaves_empty_reads_as_empty_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    com.enter_com()
    import comtypes

    unnamed = [(1, 1, "{0.0.1.00000000}.{9e3c-b2}", None)]
    enumerator = fake_enumerator(run.core_audio(), unnamed)

    def create(clsid: Any, interface: Any) -> Any:
        return enumerator().QueryInterface(interface)

    monkeypatch.setattr(comtypes, "CoCreateInstance", create)
    log = list[str]()
    log_releases(monkeypatch, log)
    assert run.devices().inputs == ("",)
    assert log == ["clear 0", "clear 31"]


def test_the_real_executor_raises_until_the_sound_starts() -> None:
    with pytest.raises(RuntimeError) as error:
        run.set_mic_volume(SetMicVolume(0.5), print)
    assert str(error.value) == "the sound is not started"
