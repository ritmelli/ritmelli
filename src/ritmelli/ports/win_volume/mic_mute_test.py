import ctypes
import sys
from collections.abc import Callable, Iterator
from ctypes import POINTER, Structure, c_float, c_int, c_ubyte, c_uint, c_void_p
from typing import Any, ClassVar, NamedTuple

import pytest

from ritmelli.audio.ring import target_of
from ritmelli.ports.win_volume import com, run
from ritmelli.ports.win_volume.run_test import fake_device, fake_enumerator
from ritmelli.ports.win_volume.volume_test import SDK_ORDER, UNPLUGGED, VOLUME

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Core Audio")

CALLBACK = "{657804FA-D6AD-4496-8A60-352752AF4F89}"
BUS_READ = ("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 24)
SDK_TABLE = (
    *SDK_ORDER,
    "GetVolumeStepInfo",
    "VolumeStepUp",
    "VolumeStepDown",
    "QueryHardwareSupport",
    "GetVolumeRange",
)
FIRST = "{5D2A-A1}"
SECOND = "{7E1F-D4}"
NOWHERE = "{9E3C-B2}"


class Notification(Structure):
    _fields_ = [
        ("guidEventContext", c_ubyte * 16),
        ("bMuted", c_int),
        ("fMasterVolume", c_float),
        ("nChannels", c_uint),
        ("afChannelVolumes", c_float * 1),
    ]


class Mic:
    def __init__(self, guid: str, bus: str) -> None:
        self.guid, self.bus = guid, bus
        self.muted = self.unplugged = False
        self.called, self.listeners = list[str](), list[Any]()

    def notify(self, muted: bool) -> None:
        context, volumes = (c_ubyte * 16)(*range(1, 17)), (c_float * 1)(0.5)
        told = Notification(context, muted, 0.5, 1, volumes)
        for listener in self.listeners:
            listener.OnNotify(ctypes.byref(told))

    def unplug(self) -> None:
        self.unplugged = True
        self.listeners.clear()

    def answers(self) -> None:
        from comtypes import ReturnHRESULT

        if self.unplugged:
            raise ReturnHRESULT(UNPLUGGED, "unplugged")

    def RegisterControlChangeNotify(self, listener: Any) -> None:
        self.listeners.append(listener.QueryInterface(listener.__com_interface__))

    def UnregisterControlChangeNotify(self, listener: Any) -> None:
        self.listeners.remove(listener)

    def GetMute(self, muted: Any) -> None:
        muted[0] = self.muted


class Pc(NamedTuple):
    mics: list[Mic]
    alive: Callable[[], int]

    def plug(self, guid: str, bus: str) -> Mic:
        self.mics.append(Mic(guid, bus))
        return self.mics[-1]


def slot(name: str) -> Callable[..., None]:
    def called(endpoint: Any, this: Any, passed: Any) -> None:
        endpoint.mic.called.append(name)
        endpoint.mic.answers()
        getattr(endpoint.mic, name)(passed)

    return called


def sdk_volume() -> Any:
    from ctypes import HRESULT

    from comtypes import GUID, STDMETHOD, IUnknown

    def interface(iid: str, takes: dict[str, Any]) -> type[Any]:
        methods = [STDMETHOD(HRESULT, name, [each]) for name, each in takes.items()]
        named = {"_iid_": GUID(iid), "_methods_": methods}
        return type("Sdk", (IUnknown,), named)

    callback = interface(CALLBACK, {"OnNotify": POINTER(Notification)})
    takes: dict[str, Any] = dict.fromkeys(SDK_TABLE, c_void_p)
    takes |= dict.fromkeys(SDK_TABLE[:2], POINTER(callback))
    return interface(VOLUME, takes | {"GetMute": POINTER(c_int)})


@pytest.fixture
def pc(monkeypatch: pytest.MonkeyPatch) -> Iterator[Pc]:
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
            self.mic = mic

        def IPropertyStore_GetValue(self, this: Any, key: Any, value: Any) -> int:
            if (str(key[0].fmtid), key[0].pid) != BUS_READ:
                return 0
            text = ctypes.byref(value[0], 8)
            return ctypes.windll.shlwapi.SHStrDupW(self.mic.bus, text)

        def Activate(self, iid: Any, context: int, params: int | None) -> Any:
            self.mic.answers()
            return self.QueryInterface(comtypes.IUnknown)

    for name in SDK_TABLE:
        setattr(Endpoint, name, slot(name))

    class Plugged(fake_enumerator(audio, ())):
        def EnumAudioEndpoints(self, flow: int, mask: int) -> Any:
            listed = mics if (flow, mask) == (run.CAPTURE, run.ACTIVE) else ()
            self.found = tuple(map(Endpoint, listed))
            return self.QueryInterface(audio.IMMDeviceCollection)

    def created(clsid: Any, asked: Any) -> Any:
        return Plugged().QueryInterface(asked)

    monkeypatch.setattr(comtypes, "CoCreateInstance", created)
    yield Pc(mics, Plugged.alive)
    for mic in mics:
        mic.listeners.clear()


def test_the_mute_windows_holds_is_read_until_the_microphone_leaves(pc: Pc) -> None:
    mic = pc.plug(FIRST, "USB")
    read = run.MicMute().of(target_of(FIRST))
    assert read is not None
    mic.muted = True
    mic.notify(True)
    held = read(), read()
    assert mic.called == ["RegisterControlChangeNotify", "GetMute", "GetMute"]
    mic.muted = False
    mic.notify(False)
    assert (held, read()) == ((True, True), False)
    mic.unplug()
    assert read() is None


def test_a_mute_undone_between_two_reads_is_read_once(pc: Pc) -> None:
    mic = pc.plug(FIRST, "USB")
    read = run.MicMute().of(target_of(FIRST))
    assert read is not None
    mic.notify(True)
    mic.notify(False)
    assert (read(), read()) == (True, False)


def test_a_change_of_volume_alone_is_no_mute(pc: Pc) -> None:
    mic = pc.plug(FIRST, "USB")
    read = run.MicMute().of(target_of(FIRST))
    assert read is not None
    mic.notify(False)
    assert read() is False


def test_only_a_microphone_on_a_bus_of_known_delay_has_a_reader(pc: Pc) -> None:
    timed = ["HDAUDIO", "USB", "TUSBAUDIO_ENUM", "BTHENUM", "BTHHFENUM"]
    for number, bus in enumerate(["ROOT", "A_BUS_NO_ONE_KNOWS", *timed]):
        pc.plug(f"{{{number}}}", bus)
    mute = run.MicMute()
    assert [mic.bus for mic in pc.mics if mute.of(target_of(mic.guid))] == timed


def test_another_target_ends_the_notifications_of_the_first_and_leaves_no_pointer(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = pc.plug(FIRST, "USB"), pc.plug(SECOND, "USB")
    entered, listening = list[str](), list[tuple[int, int]]()
    monkeypatch.setattr(run, "enter_com", lambda: entered.append("enter"))
    mute, read = run.MicMute(), None
    for guid in (FIRST, SECOND, NOWHERE):
        read = mute.of(target_of(guid))
        listening.append((len(first.listeners), len(second.listeners)))
    assert (read, listening) == (None, [(1, 0), (0, 1), (0, 0)])
    assert (entered, pc.alive()) == (["enter"] * 3, 0)


def test_a_microphone_that_left_has_no_reader_until_it_is_back(pc: Pc) -> None:
    mic, mute = pc.plug(FIRST, "USB"), run.MicMute()
    pc.plug(SECOND, "USB")
    for _ in range(2):
        mic.unplug()
        assert mute.of(target_of(FIRST)) is None
        mic.unplugged = False
        read = mute.of(target_of(FIRST))
        assert read is not None and read() is False
    mic.unplug()
    assert mute.of(target_of(SECOND)) is not None
