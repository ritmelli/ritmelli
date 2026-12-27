import ctypes
import gc
import sys
import threading
from collections.abc import Callable, Iterator
from ctypes import POINTER, Structure, c_float, c_int, c_ubyte, c_uint, c_void_p
from pathlib import Path
from typing import Any, ClassVar, NamedTuple

import pytest

import ritmelli
from ritmelli.audio.ring import target_of
from ritmelli.ports.process.run import run as run_process
from ritmelli.ports.win_volume import com, run
from ritmelli.ports.win_volume.run_test import fake_device, fake_enumerator, give_text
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
REGISTER, UNREGISTER = SDK_TABLE[:2]
FIRST = "{2bbe1fa3-cb94-468d-bd1a-f368a02f92a8}"
SAME_TARGET = "{eee5771f-525f-4fb5-ba4e-c26277176b65}"
SECOND = "{7E1F-D4}"
NOWHERE = "{9E3C-B2}"
E_UNEXPECTED = 0x8000FFFF - (1 << 32)
E_OUTOFMEMORY = 0x8007000E - (1 << 32)
REGDB_E_CLASSNOTREG = 0x80040154 - (1 << 32)
ENDS_WITH_TWO_REGISTRATIONS = """
import threading
import pytest
from ritmelli.audio.ring import target_of
from ritmelli.ports.win_volume import run
from ritmelli.ports.win_volume.mic_mute_test import FIRST, fake_pc
class Printed(list):
    append = staticmethod(print)
def look_up():
    mute.of(target_of(FIRST))
    looked_up.set()
    threading.Event().wait()
mute, looked_up = run.MicMute(), threading.Event()
fake_pc(pytest.MonkeyPatch()).plug(FIRST, "USB").called = Printed()
threading.Thread(target=look_up, daemon=True).start()
looked_up.wait()
mute.of(target_of(FIRST))
"""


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
        self.guid, self.bus, self.id_failure = guid, bus, 0
        self.muted = self.unplugged = False
        self.called = list[str]()
        self.failing, self.context = "", range(1, 17)
        self.threads, self.held = set[int](), list[int]()
        self.listeners, self.meanwhile = list[tuple[Any, Any]](), list[bool]()

    def reached(self, method: str) -> None:
        from comtypes import ReturnHRESULT

        self.called.append(method)
        self.threads.add(threading.get_ident())
        if self.unplugged or method == self.failing:
            raise ReturnHRESULT(UNPLUGGED, "unplugged")

    def mute(self, on: bool) -> None:
        self.muted = on
        in_a_thread(self.notify)

    def notify(self) -> None:
        context, volumes = (c_ubyte * 16)(*self.context), (c_float * 1)(0.5)
        told = Notification(context, self.muted, 0.5, 1, volumes)
        for _, listener in self.listeners:
            listener.OnNotify(ctypes.byref(told))


class Pc(NamedTuple):
    mics: list[Mic]
    alive: Callable[[], int]

    def plug(self, guid: str, bus: str) -> Mic:
        self.mics.append(Mic(guid, bus))
        return self.mics[-1]


def in_a_thread(work: Callable[[], object]) -> int | None:
    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    return thread.ident


def slot(name: str) -> Callable[..., None]:
    def called(endpoint: Any, this: Any, passed: Any) -> None:
        mic, listener = endpoint.mic, (endpoint, passed)
        if name == UNREGISTER:
            mic.held.append(len(endpoint._instances_))
            mic.listeners = [each for each in mic.listeners if each != listener]
        mic.reached(name)
        if name == REGISTER:
            passed.QueryInterface(passed.__com_interface__)
            mic.listeners.append(listener)
        while mic.meanwhile:
            mic.mute(mic.meanwhile.pop(0))
        if name == "GetMute":
            passed[0] = mic.muted

    return called


def always(answer: Any) -> Callable[..., Any]:
    def called(*passed: Any) -> Any:
        return answer

    return called


def sdk_volume() -> type[Any]:
    from ctypes import HRESULT

    from comtypes import GUID, STDMETHOD, IUnknown

    def interface(iid: str, takes: dict[str, Any]) -> type[Any]:
        methods = [STDMETHOD(HRESULT, name, [each]) for name, each in takes.items()]
        return type("Sdk", (IUnknown,), {"_iid_": GUID(iid), "_methods_": methods})

    callback = interface(CALLBACK, {"OnNotify": POINTER(Notification)})
    takes: dict[str, Any] = dict.fromkeys(SDK_TABLE, c_void_p)
    takes |= dict.fromkeys((REGISTER, UNREGISTER), POINTER(callback))
    return interface(VOLUME, takes | {"GetMute": POINTER(c_int)})


def fake_pc(monkeypatch: pytest.MonkeyPatch) -> Pc:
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

        def IMMDevice_GetId(self, this: Any, endpoint: Any) -> int:
            failure = self.mic.id_failure
            return failure or device.IMMDevice_GetId(self, this, endpoint)

        def IPropertyStore_GetValue(self, this: Any, key: Any, value: Any) -> int:
            if (str(key[0].fmtid), key[0].pid) != BUS_READ:
                return 0
            return give_text(self.mic.bus, value)

        def Activate(self, iid: Any, context: int, params: int | None) -> Any:
            self.mic.reached("Activate")
            return self.QueryInterface(comtypes.IUnknown)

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
    made = fake_pc(monkeypatch)
    gc.disable()
    yield made
    gc.enable()
    assert made.alive() == 0


def test_the_mute_windows_holds_is_read_until_the_microphone_leaves(pc: Pc) -> None:
    other, mic = pc.plug(SECOND, "USB"), pc.plug(FIRST, "USB")
    read = run.MicMute().of(target_of(FIRST))
    assert read is not None
    mic.muted = True
    assert read() is True
    assert mic.called == ["Activate", REGISTER, "GetMute"]
    mic.muted = False
    assert read() is False
    mic.unplugged = True
    mic.listeners.clear()
    assert read() is None
    assert other.called == []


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
    looked_up = list[tuple[Any, int, bool]]()
    for failure in failures:
        with monkeypatch.context() as windows:
            windows.setattr(*failure)
            failed, alive = mute.of(target_of(FIRST)), pc.alive()
        looked_up.append((failed, alive, mute.of(target_of(FIRST)) is not None))
    assert looked_up == [(None, 0, True)] * len(failures)
    assert log == ["enter", *["create"] * 6]
    old = [run.MicMute().of(target_of(FIRST))]
    first.reached = lambda method: old.clear()
    old.append(mute.of(target_of(FIRST)))
    monkeypatch.setattr(run.core_audio().IAudioEndpointVolume, UNREGISTER, None)
    with pytest.raises(TypeError):
        mute.of(target_of(FIRST))
    assert [read() for read in old if read] == [None]
    first.listeners.clear()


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


@pytest.mark.timeout(40)
def test_the_end_of_the_program_asks_windows_nothing_of_a_registration_still_held(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(Path(ritmelli.__file__).parents[1]))
    ended = run_process([sys.executable, "-c", ENDS_WITH_TWO_REGISTRATIONS], 30)
    assert ended == (0, f"Activate\n{REGISTER}\n" * 2)
