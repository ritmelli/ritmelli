import ctypes
import sys
import threading
from collections.abc import Callable, Iterator
from ctypes import POINTER, Structure, c_float, c_int, c_uint, c_void_p
from functools import cache
from typing import Any, ClassVar, NamedTuple

import pytest

from ritmelli.audio.ring import target_of
from ritmelli.ports.win_volume import com, run
from ritmelli.ports.win_volume.run_test import fake_device, fake_enumerator, give_text
from ritmelli.ports.win_volume.volume_test import SDK_ORDER, UNPLUGGED, VOLUME

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Core Audio")

BUS_READ = ("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 24)
CALLBACK = "{657804FA-D6AD-4496-8A60-352752AF4F89}"
SDK_TABLE = (
    *SDK_ORDER,
    "GetVolumeStepInfo",
    "VolumeStepUp",
    "VolumeStepDown",
    "QueryHardwareSupport",
    "GetVolumeRange",
)
FIRST = "{2bbe1fa3-cb94-468d-bd1a-f368a02f92a8}"
SAME_TARGET = "{eee5771f-525f-4fb5-ba4e-c26277176b65}"
SECOND = "{7E1F-D4}"
NOWHERE = "{9E3C-B2}"
E_UNEXPECTED = 0x8000FFFF - (1 << 32)
E_OUTOFMEMORY = 0x8007000E - (1 << 32)
REGDB_E_CLASSNOTREG = 0x80040154 - (1 << 32)


class Mic:
    def __init__(self, guid: str, bus: str) -> None:
        self.guid, self.bus, self.id_failure = guid, bus, 0
        self.muted = self.unplugged = False
        self.called, self.threads = list[str](), set[int]()
        self.listeners, self.meanwhile = list[Any](), list[Callable[[], object]]()

    def log(self, method: str) -> None:
        self.called.append(method)
        self.threads.add(threading.get_ident())

    def released(self) -> None:
        self.log("Release")

    def reached(self, method: str) -> None:
        from comtypes import ReturnHRESULT

        self.log(method)
        if self.unplugged:
            raise ReturnHRESULT(UNPLUGGED, "unplugged")
        while self.meanwhile:
            self.meanwhile.pop()()

    def tell(self, *states: bool) -> None:
        """A change of the volume alone tells the state the mute already has."""

        def told() -> None:
            for self.muted in states:
                notification = sdk_callback()[0](muted=self.muted)
                for listener in self.listeners:
                    listener.OnNotify(notification)

        thread = threading.Thread(target=told)
        thread.start()
        thread.join()


class Pc(NamedTuple):
    mics: list[Mic]
    alive: Callable[[], int]

    def plug(self, guid: str, bus: str) -> Mic:
        self.mics.append(Mic(guid, bus))
        return self.mics[-1]


def slot(name: str) -> Callable[..., None]:
    def called(endpoint: Any, this: Any, passed: Any) -> None:
        if name == "GetMute":
            passed[0] = endpoint.mic.muted
        if name == "UnregisterControlChangeNotify":
            endpoint.mic.listeners.remove(passed)
        endpoint.mic.reached(name)
        if name == "RegisterControlChangeNotify":
            endpoint.mic.listeners.append(passed.QueryInterface(sdk_callback()[1]))

    return called


def always(answer: Any) -> Callable[..., Any]:
    def called(*passed: Any) -> Any:
        return answer

    return called


@cache
def sdk_callback() -> tuple[type[Any], type[Any]]:
    from ctypes import HRESULT

    from comtypes import GUID, STDMETHOD, IUnknown

    class Notification(Structure):
        _fields_ = [
            ("context", GUID),
            ("muted", c_int),
            ("volume", c_float),
            ("channels", c_uint),
            ("volumes", c_float * 1),
        ]

    methods = [STDMETHOD(HRESULT, "OnNotify", [POINTER(Notification)])]
    named = {"_iid_": GUID(CALLBACK), "_methods_": methods}
    return Notification, type("SdkCallback", (IUnknown,), named)


def sdk_volume() -> type[Any]:
    from ctypes import HRESULT

    from comtypes import GUID, STDMETHOD, IUnknown

    takes: dict[str, Any] = dict.fromkeys(SDK_TABLE, c_void_p)
    takes["GetMute"] = POINTER(c_int)
    for name in SDK_TABLE[:2]:
        takes[name] = POINTER(sdk_callback()[1])
    methods = [STDMETHOD(HRESULT, name, [each]) for name, each in takes.items()]
    return type("Sdk", (IUnknown,), {"_iid_": GUID(VOLUME), "_methods_": methods})


def plugged(monkeypatch: pytest.MonkeyPatch) -> Pc:
    com.enter_com()
    import comtypes

    audio, mics = run.core_audio(), list[Mic]()
    device = fake_device(audio)

    class Endpoint(device):
        _com_interfaces_: ClassVar[list[Any]] = [
            audio.IMMDevice,
            audio.IPropertyStore,
            sdk_volume(),
        ]

        def __init__(self, mic: Mic) -> None:
            device.__init__(self, f"{{0.0.1.00000000}}.{mic.guid}", None)
            self.mic, self.gone = mic, always(None)

        def IMMDevice_GetId(self, this: Any, endpoint: Any) -> int:
            failure = self.mic.id_failure
            return failure or device.IMMDevice_GetId(self, this, endpoint)

        def IPropertyStore_GetValue(self, this: Any, key: Any, value: Any) -> int:
            if (str(key[0].fmtid), key[0].pid) != BUS_READ:
                return 0
            return give_text(self.mic.bus, value)

        def Activate(self, iid: Any, context: int, params: int | None) -> Any:
            self.mic.reached("Activate")
            self.gone = self.mic.released
            return self.QueryInterface(comtypes.IUnknown)

        def _final_release_(self) -> None:
            self.gone()

    for name in SDK_TABLE:
        setattr(Endpoint, name, slot(name))

    class Plugged(fake_enumerator(audio, ())):
        def EnumAudioEndpoints(self, flow: int, mask: int) -> Any:
            listed = mics if (flow, mask) == (1, 1) else ()
            self.found = tuple(map(Endpoint, listed))
            return self.QueryInterface(audio.IMMDeviceCollection)

    def created(clsid: Any, asked: Any) -> Any:
        return Plugged().QueryInterface(asked)

    monkeypatch.setattr(comtypes, "CoCreateInstance", created)
    return Pc(mics, Plugged.alive)


@pytest.fixture
def pc(monkeypatch: pytest.MonkeyPatch) -> Iterator[Pc]:
    """The thread of pytest goes on, so a scenario ends its last lookup with another."""
    windows = plugged(monkeypatch)
    yield windows
    assert windows.alive() == 0


def test_the_mute_windows_holds_is_read_until_the_microphone_leaves(pc: Pc) -> None:
    other, mic = pc.plug(SECOND, "USB"), pc.plug(FIRST, "USB")
    read = run.MicMute().of(target_of(FIRST))
    assert read is not None
    mic.muted = True
    assert read() is True
    assert mic.called == ["Activate", SDK_TABLE[0], "GetMute"]
    mic.muted = False
    assert read() is False
    mic.unplugged = True
    assert read() is None
    assert other.called == []
    assert run.MicMute().of(target_of(NOWHERE)) is None


def test_the_mute_is_read_only_on_a_bus_of_known_delay(pc: Pc) -> None:
    timed = ["HDAUDIO", "USB", "TUSBAUDIO_ENUM", "BTHENUM", "BTHHFENUM"]
    for number, bus in enumerate(["ROOT", "A_BUS_NO_ONE_KNOWS", *timed]):
        pc.plug(f"{{{number}}}", bus)
    mute = run.MicMute()
    assert [mic.bus for mic in pc.mics if mute.of(target_of(mic.guid))] == timed
    assert mute.of(target_of(NOWHERE)) is None


def test_no_mute_is_read_while_two_microphones_have_the_target(pc: Pc) -> None:
    mute, target = run.MicMute(), target_of(FIRST)
    assert target_of(SAME_TARGET) == target
    for bus in ("USB", "ROOT"):
        both = [pc.plug(FIRST, "USB"), pc.plug(SAME_TARGET, bus)]
        assert mute.of(target) is None
        assert [mic.called for mic in both] == [[], []]
        pc.mics.remove(both[1])
        assert mute.of(target) is not None
        pc.mics.clear()
        assert mute.of(target) is None


def test_a_lookup_windows_fails_finds_no_mute_and_the_next_one_does(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    import comtypes

    def unregistered(clsid: Any, asked: Any) -> Any:
        raise ctypes.WinError(REGDB_E_CLASSNOTREG)

    first, second, mute = pc.plug(FIRST, "USB"), pc.plug(SECOND, "USB"), run.MicMute()
    ole32, log = ctypes.windll.ole32, list[str]()
    enter, create = ole32.CoInitializeEx, comtypes.CoCreateInstance

    def entering(reserved: None, mode: int) -> int:
        log.append("enter")
        return enter(reserved, mode)

    def creating(clsid: Any, asked: Any) -> Any:
        log.append("create")
        return create(clsid, asked)

    monkeypatch.setattr(com, "_entered", threading.local())
    monkeypatch.setattr(ole32, "CoInitializeEx", entering)
    monkeypatch.setattr(comtypes, "CoCreateInstance", creating)
    failures: list[tuple[Any, str, Any]] = [
        (ole32, "CoInitializeEx", always(E_UNEXPECTED)),
        (comtypes, "CoCreateInstance", unregistered),
        (second, "id_failure", E_OUTOFMEMORY),
        (first, "unplugged", True),
    ]
    looked_up = list[tuple[Any, bool]]()
    for failure in failures:
        with monkeypatch.context() as windows:
            windows.setattr(*failure)
            failed = mute.of(target_of(FIRST))
        looked_up.append((failed, mute.of(target_of(FIRST)) is not None))
    assert looked_up == [(None, True)] * len(failures)
    assert log == ["enter", *["create"] * 6]
    assert mute.of(target_of(NOWHERE)) is None


def test_an_error_of_the_program_is_not_taken_for_one_of_windows(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    import comtypes

    monkeypatch.setattr(comtypes, "CoCreateInstance", None)
    with pytest.raises(TypeError):
        run.MicMute().of(target_of(FIRST))
    monkeypatch.setattr(comtypes, "CoCreateInstance", always(None))
    with pytest.raises(AttributeError):
        run.MicMute().of(target_of(FIRST))
